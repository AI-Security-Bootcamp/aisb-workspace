"""Serving views: `http://view-<name>.localhost:<Workspace's port>/`.

A view is a page the assistant wrote (core/views.py), often from lab data that is adversarial on
purpose. Like a forwarded port (proxy.py), each has a host name, and so an origin, of its own:
its scripts, modules and storage work as on any website, but it cannot read or script
Workspace's page or another view's. (Only views of the same name in two labs share one.)

Every request for such a name ends here, WebSockets included. The origin check in access.py
would let a view's page open a WebSocket to its own address, so none may reach Workspace's.
"""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.middleware.exceptions import ExceptionMiddleware
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .pages import page, refuse, workspace_link

_VIEW_HOST = re.compile(r"view-([a-z0-9-]+)\.localhost")


def view_name(host: str) -> str | None:
    """The view a Host header asks for, as in `view-roc.localhost:8765`; None for any other host."""
    try:
        match = _VIEW_HOST.fullmatch(urlsplit(f"//{host}").hostname or "")
    except ValueError:
        return None
    return match.group(1) if match else None


class ViewSites:
    """ASGI middleware that serves requests for `view-<name>.localhost` and passes the rest on."""

    def __init__(
        self, app: ASGIApp, folder_of: Callable[[str], Path | None], on_request: Callable[[str], None]
    ):
        self._app = app
        self._folder_of = folder_of
        self._on_request = on_request

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        relayed = scope["type"] in ("http", "websocket")
        name = view_name(Headers(scope=scope).get("host", "")) if relayed else None
        if name is None:
            await self._app(scope, receive, send)
            return
        folder = self._folder_of(name)
        if folder is None or scope["type"] == "websocket":
            body = (
                "<p>It belongs to another lab, or no longer exists. Open its lab in "
                f"{workspace_link(scope)}, then reload this page.</p>"
            )
            await refuse(scope, receive, send, 404, page(f"The view “{name}” is not open", body))
            return
        self._on_request(name)
        # Inside the folder only: StaticFiles refuses paths and links that lead out of it.
        site = ExceptionMiddleware(StaticFiles(directory=folder, html=True))
        await site(scope, receive, _unsaved(send))


def _unsaved(send: Send) -> Send:
    """`send`, telling the browser to ask again for each file: a view can be rewritten at any time."""

    async def sending(message: Message) -> None:
        if message["type"] == "http.response.start":
            message = {**message, "headers": [*message.get("headers", []), (b"cache-control", b"no-cache")]}
        await send(message)

    return sending
