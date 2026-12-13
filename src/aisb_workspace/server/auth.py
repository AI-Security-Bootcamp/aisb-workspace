"""Keeping people who are not the participant out of a running Workspace.

Workspace executes code, so reaching it must not be enough to use it: hosts are
sometimes shared, and a forwarded port can end up exposed. Access works like
Jupyter's: the link printed at start-up carries a secret token, the first visit
trades it for a cookie, and every later request (pages, files, the WebSocket)
must present the cookie.

Participants are trusted (see AGENTS.md), so one token per user account is
enough; it is kept in the user's home directory so the link survives restarts.
"""

import os
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from starlette.datastructures import Headers
from starlette.responses import HTMLResponse, RedirectResponse
from starlette.types import ASGIApp, Receive, Scope, Send

TOKEN_PARAMETER = "token"
# WebSocket close code for "not allowed" (4000-4999 are for applications).
WEBSOCKET_FORBIDDEN = 4403

_DENIED_PAGE = """<!doctype html><meta charset="utf-8"><title>AISB Workspace</title>
<body style="font: 16px system-ui; max-width: 34em; margin: 4em auto; line-height: 1.5">
<h1 style="font-size: 1.3em">This Workspace needs its access link</h1>
<p>Open the full link that was printed in the terminal when Workspace started.
It ends in <code>?token=…</code>.</p>"""


def load_or_create_token(path: Path | None = None) -> str:
    """The user's access token, created on first use and readable only by them."""
    path = path or Path.home() / ".config" / "aisb-workspace" / "token"
    if path.is_file() and (token := path.read_text().strip()):
        path.chmod(0o600)  # in case it was created or copied with wider permissions
        return token
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Create the file with owner-only permissions from the start.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(token)
    return token


class TokenAuth:
    """ASGI middleware that lets a request through only with the token or its cookie."""

    def __init__(self, app: ASGIApp, token: str):
        self._app = app
        self._token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        cookie_name = _cookie_name(headers)
        offered = parse_qs(scope["query_string"].decode()).get(TOKEN_PARAMETER, [""])[0]

        if scope["type"] == "http" and offered and self._matches(offered):
            # First visit with the link: remember the browser, then drop the token from the URL.
            response = RedirectResponse(scope["path"], status_code=303)
            # "lax", not "strict": the link is often clicked in another web page (a browser-based
            # terminal or mail), and a strict cookie would not survive that first redirect.
            # Nothing changes state over GET, and the WebSocket checks its origin itself.
            response.set_cookie(cookie_name, self._token, httponly=True, samesite="lax")
            await response(scope, receive, send)
        elif not self._matches(_cookies(headers).get(cookie_name, "")):
            await self._deny(scope, receive, send)
        elif scope["type"] == "websocket" and not _same_origin(headers):
            # A page from another site (or another local port) must not drive this session.
            await self._deny(scope, receive, send)
        else:
            await self._app(scope, receive, send)

    def _matches(self, candidate: str) -> bool:
        return secrets.compare_digest(candidate.encode(), self._token.encode())

    @staticmethod
    async def _deny(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            # Accept before closing: a browser only sees the close code of a socket that opened,
            # and the interface uses the code to tell "not signed in" from "server down".
            await receive()
            await send({"type": "websocket.accept"})
            await send({"type": "websocket.close", "code": WEBSOCKET_FORBIDDEN})
        else:
            await HTMLResponse(_DENIED_PAGE, status_code=401)(scope, receive, send)


def _cookie_name(headers: Headers) -> str:
    """Cookies ignore ports, so each Workspace on a machine needs its own cookie name."""
    port = urlsplit(f"//{headers.get('host', '')}").port or 80
    return f"aisb_workspace_{port}"


def _cookies(headers: Headers) -> dict[str, str]:
    pairs = (item.strip().split("=", 1) for item in headers.get("cookie", "").split(";") if "=" in item)
    return {name: value for name, value in pairs}


def _same_origin(headers: Headers) -> bool:
    origin = headers.get("origin")
    return origin is None or urlsplit(origin).netloc == headers.get("host")
