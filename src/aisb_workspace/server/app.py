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
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from ..core.registry import IDENTITY_PATH
from ..core.terminal import TerminalUnavailable
from .access import LocalOnly
from .operations import Operation, OperationError, as_operation_error
from .proxy import ForwardedPorts, relay_client
from .view_sites import ViewSites
from .workspace import Workspace

log = logging.getLogger(__name__)

# The built interface (see ui/); absent in a source checkout until it is built.
STATIC_DIR = Path(__file__).parent / "static"

_NOT_BUILT_PAGE = """<!doctype html><meta charset="utf-8"><title>AISB Workspace</title>
<body style="font: 16px system-ui; max-width: 34em; margin: 4em auto; line-height: 1.5">
<h1 style="font-size: 1.3em">The interface has not been built</h1>
<p>Run <code>npm install && npm run build</code> in the <code>ui/</code> folder, then reload.</p>"""


# Operations that only answer a question: see "Questions" below.
_QUESTIONS = {"complete", "inspect", "locate", "signature", "assistant_models"}


def create_app(workspace: Workspace, static_dir: Path = STATIC_DIR) -> FastAPI:
    tab_numbers = itertools.count(1)
    relaying = relay_client()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # The page should load at once; the kernel takes a few seconds to start.
        workspace.start()
        yield
        await workspace.close()
        await relaying.aclose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    # Requests for `<port>.localhost` go to that port on this machine, the rest to Workspace.
    app.add_middleware(
        ForwardedPorts,
        is_forwarded=workspace.ports.is_forwarded,
        on_request=workspace.port_requested,
        client=relaying,
    )
    # Requests for `view-<name>.localhost` are for that view's files.
    app.add_middleware(ViewSites, folder_of=workspace.view_folder, on_request=workspace.view_requested)
    # Added last, so it comes first: nothing is served or relayed to other sites.
    app.add_middleware(LocalOnly)

    @app.websocket("/ws")
    async def websocket(socket: WebSocket) -> None:
        await socket.accept()
        tab = f"tab{next(tab_numbers)}"
        outbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()

        async def send_events() -> None:
            while True:
                await socket.send_json(await outbox.get())

        # Operations are carried out one at a time, in the order the tab sent them: edits to a
        # cell must not overtake each other. A `ping` is answered as it arrives instead, so a
        # slow operation (opening a lab) never makes a live connection look dead.
        waiting: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()
        disconnected = asyncio.Event()

        async def perform(message: dict[str, Any]) -> None:
            # Looked up for each message: opening another lab replaces the operations.
            reply = await _perform(workspace.operations, message, tab)
            if "req" in message:
                outbox.put_nowait({"type": "reply", "req": message["req"], **reply})

        async def perform_in_order() -> None:
            while (message := await waiting.get()) is not None and not disconnected.is_set():
                await perform(message)

        # Questions (editor help, which says what code it is about, and the assistant's models) need
        # no place in the order, and the answer can take seconds (from the kernel, jedi or Claude
        # Code): they run beside the queue, where they cannot hold up a Stop or a Run sent after them.
        answering: set[asyncio.Task[None]] = set()

        sender = asyncio.create_task(send_events())
        performer = asyncio.create_task(perform_in_order())
        workspace.attach(tab, outbox.put_nowait)
        try:
            while True:
                message = await socket.receive_json()
                if message.get("op") == "ping":
                    outbox.put_nowait({"type": "reply", "req": message.get("req")})
                elif message.get("op") in _QUESTIONS:
                    answering.add(task := asyncio.create_task(perform(message)))
                    task.add_done_callback(answering.discard)
                else:
                    waiting.put_nowait(message)
        except WebSocketDisconnect:
            pass
        finally:
            # The operation under way finishes, as it would have before; those still waiting are
            # dropped, as unread messages of a closed connection always were.
            disconnected.set()
            waiting.put_nowait(None)
            for task in answering:
                task.cancel()  # nobody is left to read the answer
            await performer
            workspace.detach(tab)
            sender.cancel()

    @app.websocket("/terminal")
    async def terminal(socket: WebSocket) -> None:
        """The terminal panel: output of the tmux client out, typing and resizes in (core/terminal.py)."""
        await socket.accept()
        cols, rows = int(socket.query_params.get("cols", 80)), int(socket.query_params.get("rows", 24))
        output: asyncio.Queue[bytes | None] = asyncio.Queue()
        try:
            client = workspace.terminal.attach(
                cols, rows, output.put_nowait, lambda: output.put_nowait(None), workspace.lab_environment
            )
        except TerminalUnavailable as error:
            await socket.send_json({"type": "unavailable", "message": str(error)})
            await socket.close()
            return
        # `environment`: the Python environment the session started in, for the page to compare
        # with the open lab's and offer a new session when they differ.
        await socket.send_json(
            {
                "type": "ready",
                "session": workspace.terminal.session,
                "environment": workspace.terminal_environment(),
            }
        )

        async def send_output() -> None:
            while (data := await output.get()) is not None:
                await socket.send_bytes(data)
            # The session ended ("End session", or `exit` in its last shell).
            await socket.send_json({"type": "ended"})
            await socket.close()

        sender = asyncio.create_task(send_output())
        try:
            while True:
                message = await socket.receive_json()
                if message.get("type") == "input":
                    client.write(str(message.get("data", "")).encode())
                elif message.get("type") == "resize":
                    client.resize(int(message.get("cols", cols)), int(message.get("rows", rows)))
        except (WebSocketDisconnect, RuntimeError):
            pass  # RuntimeError: the session ended and the socket was closed from this side
        finally:
            sender.cancel()
            client.close()  # detaches this client; the session goes on

    @app.get(IDENTITY_PATH)
    async def identity() -> dict[str, Any]:
        """Which instance this is, read-only (see core/registry.py). Only at Workspace's own
        address: a `<port>.localhost` request is answered by ForwardedPorts before it gets here."""
        return workspace.identity()

    app.mount("/files", workspace.serve_file, name="files")

    if (static_dir / "index.html").is_file():
        # Its name changes with every build, so a page left open across an update can tell.
        script = re.search(r'src="\./assets/([^"]+\.js)"', (static_dir / "index.html").read_text())
        workspace.interface = script.group(1) if script else ""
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
