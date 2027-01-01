"""Opening a forwarded port in the browser: `http://<port>.localhost:<Workspace's port>/`.

The participant's browser reaches Workspace through one forwarded port (VS Code
Remote-SSH, or `ssh -L`). A server a lab starts on the machine, such as
`inspect view` on port 7575, has no forward of its own. So Workspace relays it:
a request to `7575.localhost:8765` goes to `localhost:7575` on the machine, and
its answer comes back the same way. WebSockets are relayed too.

Browsers send every `*.localhost` name to the loopback address, so the address
needs no setup, and reaches Workspace through the same forward. Each port gets a
host name, not a path under Workspace's (`localhost:8765/port/7575/`), for two
reasons:

- A host name is an origin of its own. The relayed page (here, model outputs
  that may be adversarial) cannot script Workspace's page, and its WebSocket to
  Workspace is refused by the origin check in access.py.
- The relayed server sees ordinary paths from `/`, so pages that load `/assets/…`
  work without knowing they are relayed.

Only ports in the list (core/ports.py) are relayed; the participant sees and edits
that list in the interface. To the relayed server, a request looks like one from
a browser on the machine: the Host is `localhost:<port>` and an Origin of the
port's own address names its own address on the machine, so servers that check
both accept it.
"""

import asyncio
import html
import re
from collections.abc import Callable
from urllib.parse import urlsplit

import anyio
import httpx
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidHandshake
from websockets.typing import Origin

# `7575.localhost`: the relayed port is the first label.
_PORT_HOST = re.compile(r"(\d{1,5})\.localhost")
# Headers about one connection, not the request: never passed on (RFC 9110, 7.6.1).
_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
# Set by the WebSocket client itself for its own handshake.
_HANDSHAKE = {
    "host",
    "origin",
    "sec-websocket-key",
    "sec-websocket-version",
    "sec-websocket-extensions",
    "sec-websocket-protocol",
}


def forwarded_port(host: str) -> int | None:
    """The port a Host header asks for, as in `7575.localhost:8765`; None for Workspace itself."""
    try:
        hostname = urlsplit(f"//{host}").hostname or ""
    except ValueError:
        return None
    match = _PORT_HOST.fullmatch(hostname)
    port = int(match.group(1)) if match else 0
    return port if 0 < port < 65536 else None


# The page asks for this on a `<port>.localhost` address to learn whether the browser opens
# such names at all (ui/src/ports/check.ts): any answer says it does. An empty one, so a
# browser that does not log nothing.
RELAY_CHECK_PATH = "/.aisb-workspace-check"


class ForwardedPorts:
    """ASGI middleware that relays requests for `<port>.localhost` and passes the rest on to Workspace."""

    def __init__(self, app: ASGIApp, is_forwarded: Callable[[int], bool], client: httpx.AsyncClient):
        self._app = app
        self._is_forwarded = is_forwarded
        self._client = client  # see relay_client()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        relayed = scope["type"] in ("http", "websocket")
        port = forwarded_port(Headers(scope=scope).get("host", "")) if relayed else None
        if port is None:
            await self._app(scope, receive, send)
        elif not self._is_forwarded(port):
            if scope["type"] == "http" and scope["path"] == RELAY_CHECK_PATH:
                await send({"type": "http.response.start", "status": 204, "headers": []})
                await send({"type": "http.response.body", "body": b""})
            else:
                await _refuse(scope, receive, send, 404, _not_forwarded_page(scope, port))
        elif scope["type"] == "http":
            await self._relay_http(scope, receive, send, port)
        else:
            await _relay_websocket(scope, receive, send, port)

    async def _relay_http(self, scope: Scope, receive: Receive, send: Send, port: int) -> None:
        body = b""
        while True:  # requests to these servers are small: read the body whole
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        query = scope.get("query_string", b"").decode("latin-1")
        url = f"http://localhost:{port}{scope.get('raw_path', scope['path'].encode()).decode('latin-1')}"
        request = self._client.build_request(
            scope["method"],
            url + (f"?{query}" if query else ""),
            headers=_upstream_headers(scope, port, drop={"host"}) + [("host", f"localhost:{port}")],
            content=body,
        )
        try:
            response = await self._client.send(request, stream=True)
        except httpx.ConnectError:
            await _refuse(scope, receive, send, 502, _not_listening_page(port))
            return
        except httpx.HTTPError as error:
            await _refuse(scope, receive, send, 502, _broken_answer_page(port, error))
            return

        own = _own_origin(scope)
        headers = [
            (name, _relayed_location(value, port, own) if name.lower() == b"location" else value)
            for name, value in response.headers.raw
            if name.decode("latin-1").lower() not in _HOP_BY_HOP
        ]
        try:
            await send({"type": "http.response.start", "status": response.status_code, "headers": headers})
            # Streamed as it arrives (live updates, server-sent events), until either side stops.
            async with anyio.create_task_group() as streams:

                async def pass_on() -> None:
                    try:
                        async for chunk in response.aiter_raw():
                            await send({"type": "http.response.body", "body": chunk, "more_body": True})
                        await send({"type": "http.response.body", "body": b""})
                    except (httpx.HTTPError, OSError):
                        pass  # the relayed server or the browser went away mid-answer
                    streams.cancel_scope.cancel()

                async def until_the_browser_leaves() -> None:
                    while (await receive())["type"] != "http.disconnect":
                        pass
                    streams.cancel_scope.cancel()

                streams.start_soon(pass_on)
                streams.start_soon(until_the_browser_leaves)
        finally:
            await response.aclose()


def relay_client() -> httpx.AsyncClient:
    """The HTTP client that relays requests; the server closes it when it stops."""
    # No proxy from the environment, since the relayed servers are on this machine; no time
    # limit on answers, since some stream for as long as the page is open.
    return httpx.AsyncClient(trust_env=False, timeout=httpx.Timeout(None, connect=5), follow_redirects=False)


async def _relay_websocket(scope: Scope, receive: Receive, send: Send, port: int) -> None:
    """Open the same WebSocket to the relayed server, then pass messages both ways until one side closes."""
    if (await receive())["type"] != "websocket.connect":
        return
    path = scope.get("raw_path", scope["path"].encode()).decode("latin-1")
    query = scope.get("query_string", b"").decode("latin-1")
    origin = _upstream_origin(scope, port)
    try:
        upstream = await connect(
            f"ws://localhost:{port}{path}" + (f"?{query}" if query else ""),
            origin=Origin(origin) if origin else None,
            subprotocols=scope.get("subprotocols") or None,
            additional_headers=_upstream_headers(scope, port, drop=_HANDSHAKE),
            user_agent_header=None,
            compression=None,
            proxy=None,
            open_timeout=5,
            max_size=None,
        )
    except (OSError, InvalidHandshake, TimeoutError):
        await send({"type": "websocket.close", "code": 1011})  # before accepting: the browser sees a failure
        return

    await send({"type": "websocket.accept", "subprotocol": upstream.subprotocol})

    async def browser_to_server() -> None:
        while True:
            message = await receive()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            await upstream.send(text if text is not None else message.get("bytes", b""))

    async def server_to_browser() -> None:
        try:
            async for data in upstream:
                await send({"type": "websocket.send", ("text" if isinstance(data, str) else "bytes"): data})
        except ConnectionClosed:
            pass
        await send({"type": "websocket.close", "code": upstream.close_code or 1000})

    relays = [asyncio.create_task(browser_to_server()), asyncio.create_task(server_to_browser())]
    try:
        await asyncio.wait(relays, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for relay in relays:
            relay.cancel()
        await upstream.close()


def _upstream_headers(scope: Scope, port: int, drop: set[str]) -> list[tuple[str, str]]:
    """The browser's headers for the relayed server; an Origin of the port's own address is translated."""
    headers = []
    for raw_name, raw_value in scope["headers"]:
        name, value = raw_name.decode("latin-1").lower(), raw_value.decode("latin-1")
        if name in _HOP_BY_HOP or name in drop:
            continue
        if name == "origin":
            value = _upstream_origin(scope, port) or value
        headers.append((name, value))
    return headers


def _upstream_origin(scope: Scope, port: int) -> str | None:
    """The Origin to send on: the relayed port's own page counts as `http://localhost:<port>`.

    Any other origin is passed on unchanged, so the relayed server can still refuse other sites.
    """
    origin = Headers(scope=scope).get("origin")
    return f"http://localhost:{port}" if origin == _own_origin(scope) else origin


def _own_origin(scope: Scope) -> str:
    """The address the browser used for this request: `http://7575.localhost:8765`."""
    return f"http://{Headers(scope=scope).get('host', '')}"


def _relayed_location(value: bytes, port: int, own: str) -> bytes:
    """A redirect to the server's own address points at its relayed address instead."""
    location = value.decode("latin-1")
    for address in (f"http://localhost:{port}", f"http://127.0.0.1:{port}"):
        if location == address or location.startswith(address + "/"):
            return (own + location[len(address) :]).encode("latin-1")
    return value


async def _refuse(scope: Scope, receive: Receive, send: Send, status: int, page: str) -> None:
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.close", "code": 1011 if status == 502 else 1008})
        return
    headers = [(b"content-type", b"text/html; charset=utf-8")]
    start: Message = {"type": "http.response.start", "status": status, "headers": headers}
    await send(start)
    await send({"type": "http.response.body", "body": page.encode()})


_PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>{head}
<body style="font: 16px system-ui; max-width: 36em; margin: 4em auto; line-height: 1.5">
<h1 style="font-size: 1.3em">{title}</h1>{body}"""


def _not_forwarded_page(scope: Scope, port: int) -> str:
    host = Headers(scope=scope).get("host", "")
    workspace = html.escape(f"http://localhost{host[host.index(':') :] if ':' in host else ''}/")
    return _PAGE.format(
        title=f"Port {port} is not forwarded",
        head="",
        body=f"<p>Workspace only opens the ports in its <b>Ports</b> list, at the top of "
        f'<a href="{workspace}">Workspace</a>. Add port {port} there, then reload this page.</p>',
    )


def _broken_answer_page(port: int, error: Exception) -> str:
    reason = html.escape(str(error) or type(error).__name__)
    return _PAGE.format(
        title=f"Port {port} did not answer properly",
        head="",
        body=f"<p>The server on port {port} broke off: {reason}.</p>",
    )


def _not_listening_page(port: int) -> str:
    # Reloads itself, so a server that is still starting appears as soon as it listens.
    return _PAGE.format(
        title=f"Nothing is listening on port {port}",
        head='<meta http-equiv="refresh" content="2">',
        body=f"<p>No program on the machine answers on port {port} yet. This page tries again "
        "every 2 seconds; start the server, or check the port it printed.</p>",
    )
