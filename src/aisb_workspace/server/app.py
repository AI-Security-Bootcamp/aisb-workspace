"""The web server behind the interface: pages, files and one WebSocket per tab.

A browser tab keeps a WebSocket open. It sends small JSON operations ("the
participant edited cell c03", "run c05") and receives the events `LabSession`
broadcasts. The server holds all state, so reloading the page or opening a
second tab simply shows the current state again. docs/PROTOCOL.md lists the
messages.
"""

import asyncio
import itertools
import logging
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from ..assistant.agent import Assistant
from ..core.session import LabSession
from .auth import TokenAuth
from .operations import (
    Operation,
    OperationError,
    as_operation_error,
    assistant_operations,
    session_operations,
)

log = logging.getLogger(__name__)

# The built interface (see ui/); absent in a source checkout until it is built.
STATIC_DIR = Path(__file__).parent / "static"

_NOT_BUILT_PAGE = """<!doctype html><meta charset="utf-8"><title>AISB Workspace</title>
<body style="font: 16px system-ui; max-width: 34em; margin: 4em auto; line-height: 1.5">
<h1 style="font-size: 1.3em">The interface has not been built</h1>
<p>Run <code>npm install && npm run build</code> in the <code>ui/</code> folder, then reload.</p>"""


def create_app(
    session: LabSession, token: str, assistant: Assistant | None = None, static_dir: Path = STATIC_DIR
) -> FastAPI:
    background: set[asyncio.Task[Any]] = set()
    tab_numbers = itertools.count(1)

    def spawn(work: Coroutine[Any, Any, Any]) -> None:
        """Run long work (a cell run, a kernel restart) without holding up the connection."""
        task = asyncio.create_task(work)
        background.add(task)
        task.add_done_callback(_log_failure)
        task.add_done_callback(background.discard)

    operations: dict[str, Operation] = session_operations(session, spawn)
    if assistant:
        operations |= assistant_operations(assistant, spawn)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The page should load at once; the kernel takes a few seconds to start.
        spawn(session.start())
        yield
        if assistant:
            await assistant.close()
        await session.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.operations = operations
    app.add_middleware(TokenAuth, token=token)

    @app.websocket("/ws")
    async def websocket(socket: WebSocket) -> None:
        await socket.accept()
        tab = f"tab{next(tab_numbers)}"
        outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        session.subscribe(outbox.put_nowait)

        async def send_events() -> None:
            while True:
                await socket.send_json(await outbox.get())

        sender = asyncio.create_task(send_events())
        # `assistant` is null when Workspace runs without one.
        assistant_state = assistant.snapshot() if assistant else None
        outbox.put_nowait({"type": "init", "tab": tab, **session.snapshot(), "assistant": assistant_state})
        try:
            while True:
                message = await socket.receive_json()
                reply = await _perform(operations, message, tab)
                if "req" in message:
                    outbox.put_nowait({"type": "reply", "req": message["req"], **reply})
        except WebSocketDisconnect:
            pass
        finally:
            session.unsubscribe(outbox.put_nowait)
            sender.cancel()

    # Files next to the lab, so instructions can show `![](resources/plot.png)`.
    app.mount("/files", StaticFiles(directory=session.files.folder), name="files")

    if (static_dir / "index.html").is_file():
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="ui")
    else:

        @app.get("/")
        async def not_built() -> HTMLResponse:
            return HTMLResponse(_NOT_BUILT_PAGE)

    return app


async def _perform(operations: dict[str, Operation], message: dict[str, Any], tab: str) -> dict[str, Any]:
    """Carry out one operation and describe the outcome for the browser."""
    try:
        operation = operations.get(message.get("op", ""))
        if operation is None:
            raise OperationError("unknown_operation", f"Unknown operation: {message.get('op')!r}")
        return await operation(message, tab) or {}
    except Exception as error:
        refusal = as_operation_error(error)
        if refusal is None:
            log.exception("Operation %r failed", message.get("op"))
            refusal = OperationError("internal_error", "Something went wrong in Workspace; see its terminal.")
        return {"error": {"code": refusal.code, "message": str(refusal)}}


def _log_failure(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and task.exception():
        log.error("Background work failed", exc_info=task.exception())
