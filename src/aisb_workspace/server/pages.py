"""The small pages shown in place of a forwarded port or a view that cannot be opened."""

import html

from starlette.datastructures import Headers
from starlette.types import Receive, Scope, Send

_PAGE = """<!doctype html><meta charset="utf-8"><title>{title}</title>{head}
<body style="font: 16px system-ui; max-width: 36em; margin: 4em auto; line-height: 1.5">
<h1 style="font-size: 1.3em">{title}</h1>{body}"""


def page(title: str, body: str, head: str = "") -> str:
    """A page of HTML: `title` is text, `body` and `head` are HTML."""
    return _PAGE.format(title=html.escape(title), body=body, head=head)


def workspace_link(scope: Scope) -> str:
    """A link from a `<name>.localhost` address to Workspace itself."""
    host = Headers(scope=scope).get("host", "")
    address = html.escape(f"http://localhost{host[host.index(':') :] if ':' in host else ''}/")
    return f'<a href="{address}">Workspace</a>'


async def refuse(scope: Scope, receive: Receive, send: Send, status: int, content: str) -> None:
    """Answer with `status` and the page `content`; a WebSocket is closed before it opens."""
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.close", "code": 1011 if status == 502 else 1008})
        return
    headers = [(b"content-type", b"text/html; charset=utf-8")]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": content.encode()})
