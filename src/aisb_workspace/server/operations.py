"""What a browser can ask the lab session to do (see docs/PROTOCOL.md).

Each operation is a small function from the browser's message to an optional
reply. They only translate: the behaviour lives in `LabSession`.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any

from ..assistant.agent import Assistant
from ..core.document import UnknownCell
from ..core.files import FileAccessError
from ..core.session import CellLocked, LabSession
from ..labfile import FormError

Message = dict[str, Any]
Reply = dict[str, Any] | None
# An operation receives the browser's message and the id of the tab that sent it.
Operation = Callable[[Message, str], Awaitable[Reply]]
Spawn = Callable[[Coroutine[Any, Any, Any]], None]


class OperationError(Exception):
    """An operation was refused. `code` is stable; `message` is for the participant."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def as_operation_error(error: Exception) -> OperationError | None:
    """The errors a browser can cause, as the codes it is told about."""
    if isinstance(error, OperationError):
        return error
    if isinstance(error, UnknownCell):
        return OperationError("unknown_cell", str(error))
    if isinstance(error, CellLocked):
        return OperationError("cell_locked", str(error))
    if isinstance(error, FormError):
        return OperationError("invalid_value", str(error))
    if isinstance(error, FileAccessError):
        return OperationError("file_unavailable", str(error))
    if isinstance(error, KeyError | TypeError):
        return OperationError("bad_request", f"Missing or invalid field: {error}")
    return None


def session_operations(session: LabSession, spawn: Spawn) -> dict[str, Operation]:
    """The operations on the notebook and its kernel.

    Runs can take minutes, so they are handed to `spawn` rather than awaited:
    the connection stays free for edits, interrupts and further requests.
    """

    async def set_source(message: Message, tab: str) -> Reply:
        session.set_source(message["id"], message["source"], "participant", origin=tab)
        return None

    async def set_form_field(message: Message, tab: str) -> Reply:
        session.set_form_field(message["id"], message["name"], message["value"], "participant", origin=tab)
        return None

    async def insert_cell(message: Message, tab: str) -> Reply:
        cell = session.insert_cell(
            message.get("source", ""), message.get("cell_type", "code"), message.get("after"), "participant"
        )
        return {"id": cell.id}

    async def delete_cell(message: Message, tab: str) -> Reply:
        session.delete_cell(message["id"])
        return None

    async def move_cell(message: Message, tab: str) -> Reply:
        session.move_cell(message["id"], int(message["offset"]))
        return None

    async def resolve_review(message: Message, tab: str) -> Reply:
        session.resolve_review(message["id"], keep=bool(message["keep"]))
        return None

    async def keep_all_reviews(message: Message, tab: str) -> Reply:
        session.keep_all_reviews()
        return None

    async def undo(message: Message, tab: str) -> Reply:
        session.undo()
        return None

    async def redo(message: Message, tab: str) -> Reply:
        session.redo()
        return None

    async def get_solution(message: Message, tab: str) -> Reply:
        return {"source": session.solution_for(message["id"])}

    async def apply_solution(message: Message, tab: str) -> Reply:
        session.apply_solution(message["id"])
        return None

    async def reset_cell(message: Message, tab: str) -> Reply:
        session.reset_cell(message["id"])
        return None

    def require_kernel() -> None:
        """Refuse a run outright when there is no kernel, rather than queue it for nothing."""
        if session.kernel_status == "failed":
            raise OperationError(
                "kernel_unavailable", session.kernel_message or "The Python kernel is not running."
            )

    async def run(message: Message, tab: str) -> Reply:
        require_kernel()
        ids = [session.notebook.get(cell_id).id for cell_id in message["ids"]]  # reject unknown ids now
        spawn(session.run_cells(ids, "participant"))
        return None

    async def run_above(message: Message, tab: str) -> Reply:
        require_kernel()
        session.notebook.get(message["id"])
        spawn(session.run_above(message["id"], "participant"))
        return None

    async def run_all(message: Message, tab: str) -> Reply:
        require_kernel()
        spawn(session.run_all("participant"))
        return None

    async def interrupt(message: Message, tab: str) -> Reply:
        await session.interrupt()
        return None

    async def restart(message: Message, tab: str) -> Reply:
        spawn(session.restart_kernel())
        return None

    async def input_reply(message: Message, tab: str) -> Reply:
        session.answer_input(str(message["value"]))
        return None

    async def complete(message: Message, tab: str) -> Reply:
        return await session.complete(message["code"], int(message["cursor"]))

    async def inspect(message: Message, tab: str) -> Reply:
        return await session.inspect(message["code"], int(message["cursor"]))

    async def locate(message: Message, tab: str) -> Reply:
        return await session.locate(message["code"], int(message["cursor"]))

    async def comm(message: Message, tab: str) -> Reply:
        session.widgets.from_browser(message["msg_type"], message["content"], message.get("buffers", []))
        return None

    async def open_widgets(message: Message, tab: str) -> Reply:
        return {"widgets": session.widgets.open_widgets()}

    async def read_file(message: Message, tab: str) -> Reply:
        # Reading a file can block on a slow disk; keep the event loop free.
        return await asyncio.to_thread(session.read_file, message["path"])

    operations = [
        set_source, set_form_field, insert_cell, delete_cell, move_cell, resolve_review, keep_all_reviews,
        undo, redo, get_solution, apply_solution, reset_cell, run, run_above, run_all, interrupt, restart,
        input_reply, complete, inspect, locate, comm, open_widgets, read_file,
    ]  # fmt: skip
    return {operation.__name__: operation for operation in operations}


def assistant_operations(assistant: Assistant, spawn: Spawn) -> dict[str, Operation]:
    """The operations of the chat panel."""

    async def chat(message: Message, tab: str) -> Reply:
        assistant.send(str(message["text"]), message.get("focused"))
        return None

    async def assistant_interrupt(message: Message, tab: str) -> Reply:
        await assistant.interrupt()
        return None

    async def assistant_reset(message: Message, tab: str) -> Reply:
        spawn(assistant.reset())
        return None

    return {operation.__name__: operation for operation in (chat, assistant_interrupt, assistant_reset)}
