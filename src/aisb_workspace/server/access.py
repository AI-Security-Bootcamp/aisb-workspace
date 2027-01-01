"""Keeping everyone but the participant out of a running Workspace.

Workspace executes code, so reaching it must be enough only for someone who is
already on the machine. It has no login: instead it listens on the loopback
address only (see `LOOPBACK`, used by the CLI), so only programs on this machine,
or a port forwarded over SSH, can connect. Participants are trusted (see
AGENTS.md), so anyone who can open a connection on the machine may use it.

That leaves one way in from outside: a web page in the participant's own
browser, which can send requests to `localhost` too. `LocalOnly` closes it:

- Only requests addressed to `localhost` or a loopback IP pass, the same check
  Jupyter Server makes, and `<port>.localhost` for a forwarded port (proxy.py) or
  `view-<name>.localhost` for a view (view_sites.py).
  This stops DNS rebinding, where an attacker's domain is made to resolve to
  127.0.0.1: the browser then sends that domain in the Host header.
- The WebSocket, which drives the session, only accepts the page's own origin.
  Browsers let any site open a WebSocket to any address, so another site (or
  another local port, or a page relayed from a forwarded port) would otherwise
  be able to run code.

Everything else is served over GET and changes nothing, and other sites cannot
read the responses, because browsers keep pages from reading other origins.

Two ways remain for a page to act as Workspace's own, and both are closed here
and in workspace.py:

- Framing: another page (a relayed one, any site) shows Workspace in a hidden
  frame and lures clicks and keystrokes into it. Workspace's own responses say
  only Workspace may frame it (`frame-ancestors 'self'`), and VS Code's "Preview in
  Editor", whose frames have schemes no web page can have.
- Files next to the lab: HTML or SVG a lab wrote (model output, an exported
  report) would run with Workspace's origin. `/files` serves such documents in a
  sandbox of their own origin (see `Workspace.serve_file`).
"""

import ipaddress
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .proxy import forwarded_port
from .view_sites import view_name

# The only address Workspace listens on. Not configurable: listening anywhere else
# would let other machines run code, since there is no login.
LOOPBACK = "127.0.0.1"
# WebSocket close code for "not allowed" (4000-4999 are for applications).
WEBSOCKET_FORBIDDEN = 4403
# Only Workspace's own pages may show Workspace in a frame, and VS Code's "Preview in Editor" on a
# forwarded port: a webview (vscode-webview:) inside VS Code's window (vscode-file:), schemes no
# site can serve a page from. Each frame above Workspace must be allowed, not only the nearest.
# Browsers that know frame-ancestors ignore X-Frame-Options, which stays for those that do not.
NOT_FRAMED = [
    (b"content-security-policy", b"frame-ancestors 'self' vscode-webview: vscode-file:"),
    (b"x-frame-options", b"SAMEORIGIN"),
]


class LocalOnly:
    """ASGI middleware that refuses requests not addressed to this machine, or not from its own page."""

    def __init__(self, app: ASGIApp):
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        if not _addressed_to_this_machine(headers):
            await _deny(scope, receive, send, "Workspace only answers at http://localhost.")
        elif scope["type"] == "websocket" and not _same_origin(headers):
            await _deny(scope, receive, send, "")
        elif scope["type"] == "http" and not _is_another_site(headers.get("host", "")):
            # Workspace's own pages: never shown in another page's frame.
            await self._app(scope, receive, _adding_headers(send, NOT_FRAMED))
        else:
            await self._app(scope, receive, send)


async def _deny(scope: Scope, receive: Receive, send: Send, message: str) -> None:
    if scope["type"] == "websocket":
        # Accept before closing: a browser only sees the close code of a socket that opened,
        # and the interface uses the code to tell "refused" from "server down".
        await receive()
        await send({"type": "websocket.accept"})
        await send({"type": "websocket.close", "code": WEBSOCKET_FORBIDDEN})
    else:
        await PlainTextResponse(message, status_code=403)(scope, receive, send)


def _adding_headers(send: Send, extra: list[tuple[bytes, bytes]]) -> Send:
    """`send`, adding `extra` to the response's headers."""

    async def sending(message: Message) -> None:
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), *extra]}
        await send(message)

    return sending


def _addressed_to_this_machine(headers: Headers) -> bool:
    """Whether the Host header names this machine: `localhost` or a loopback IP, as Jupyter Server checks."""
    try:
        hostname = urlsplit(f"//{headers.get('host', '')}").hostname
    except ValueError:  # an unparsable Host, such as an unclosed "[::1"
        return False
    if hostname is None:
        return False
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:  # a name rather than an address
        # Browsers resolve *.localhost to the loopback address themselves, so no other site's
        # name can stand behind it.
        return hostname == "localhost" or _is_another_site(hostname)


def _is_another_site(host: str) -> bool:
    """Whether the name is that of a forwarded port or a view: sites of their own, not Workspace."""
    return forwarded_port(host) is not None or view_name(host) is not None


def _same_origin(headers: Headers) -> bool:
    # Browsers always send Origin with a WebSocket; programs on this machine may leave it out.
    origin = headers.get("origin")
    return origin is None or urlsplit(origin).netloc == headers.get("host")
