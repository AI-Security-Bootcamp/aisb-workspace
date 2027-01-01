"""What a browser can ask the lab session to do (see docs/PROTOCOL.md).

Each operation is a small function from the browser's message to an optional
reply. They only translate: the behaviour lives in `LabSession`.
"""

import asyncio
from collections.abc import Awaitable, Callable, Coroutine
from typing import Any, TypeVar

from ..assistant.agent import Assistant
from ..assistant.models import EFFORTS, available_models
from ..core.document import UnknownCell
from ..core.files import FileAccessError
from ..core.github import github_branch
from ..core.session import CellLocked, EditConflict, LabSession, SolutionNotPlaced
from ..labfile import FormError

Message = dict[str, Any]
Reply = dict[str, Any] | None
# An operation receives the browser's message and the id of the tab that sent it.
Operation = Callable[[Message, str], Awaitable[Reply]]
Spawn = Callable[[Coroutine[Any, Any, Any]], object]
Value = TypeVar("Value")


class OperationError(Exception):
    """An operation was refused. `code` is stable; `message` is for the participant."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def as_operation_error(error: Exception) -> OperationError | None:
    """The refusals a browser can cause, as the codes it is told about. None for a bug in Workspace."""
    if isinstance(error, OperationError):
        return error
    if isinstance(error, UnknownCell):
        return OperationError("unknown_cell", str(error))
    if isinstance(error, CellLocked):
        return OperationError("cell_locked", str(error))
    if isinstance(error, EditConflict):
        return OperationError("edit_conflict", str(error))
    if isinstance(error, SolutionNotPlaced):
        return OperationError("solution_not_placed", str(error))
    if isinstance(error, FormError):
        return OperationError("invalid_value", str(error))
    if isinstance(error, FileAccessError):
        return OperationError("file_unavailable", str(error))
    return None


def field(message: Message, name: str, kind: type[Value] | tuple[type, ...], default: Any = ...) -> Any:
    """A field of the browser's message, checked: a missing or mistyped one is the browser's error."""
    value = message.get(name, default)
    if value is ... or (value is not default and not isinstance(value, kind)):
        raise OperationError("bad_request", f"Missing or invalid field: {name}")
    return value


def session_operations(session: LabSession, spawn: Spawn) -> dict[str, Operation]:
    """The operations on the notebook and its kernel.

    Runs and restarts can take minutes, so they are handed to `spawn` rather
    than awaited: the connection stays free for edits, interrupts and further
    requests.
    """

    def cell_id(message: Message) -> str:
        return str(field(message, "id", str))

    async def set_source(message: Message, tab: str) -> Reply:
        # `base`, optional: the source the edit was made from, for merging (see LabSession.set_source).
        base = field(message, "base", str, None)
        session.set_source(
            cell_id(message), field(message, "source", str), "participant", origin=tab, base=base
        )
        return None

    async def set_form_field(message: Message, tab: str) -> Reply:
        value = field(message, "value", (str, int, float, bool))
        session.set_form_field(
            cell_id(message), field(message, "name", str), value, "participant", origin=tab
        )
        return None

    async def insert_cell(message: Message, tab: str) -> Reply:
        cell_type = field(message, "cell_type", str, "code")
        if cell_type not in ("code", "markdown"):
            raise OperationError("bad_request", "Missing or invalid field: cell_type")
        after = field(message, "after", str, None)
        cell = session.insert_cell(field(message, "source", str, ""), cell_type, after, "participant")
        return {"id": cell.id}

    async def delete_cell(message: Message, tab: str) -> Reply:
        session.delete_cell(cell_id(message))
        return None

    async def move_cell(message: Message, tab: str) -> Reply:
        session.move_cell(cell_id(message), field(message, "offset", int))
        return None

    async def resolve_review(message: Message, tab: str) -> Reply:
        session.resolve_review(cell_id(message), keep=field(message, "keep", bool))
        return None

    async def keep_all_reviews(message: Message, tab: str) -> Reply:
        session.keep_all_reviews()
        return None

    async def undo(message: Message, tab: str) -> Reply:
        session.undo(by=tab)
        return None

    async def redo(message: Message, tab: str) -> Reply:
        session.redo(by=tab)
        return None

    async def get_solution(message: Message, tab: str) -> Reply:
        return {"source": session.solution_for(cell_id(message))}

    async def apply_solution(message: Message, tab: str) -> Reply:
        session.apply_solution(cell_id(message))
        return None

    async def reset_cell(message: Message, tab: str) -> Reply:
        session.reset_cell(cell_id(message))
        return None

    async def lab_update_changes(message: Message, tab: str) -> Reply:
        # `before` is null if git does not have the version the copy was made from.
        before, after = session.lab_update_changes()
        return {"before": before, "after": after}

    async def dismiss_lab_update(message: Message, tab: str) -> Reply:
        session.dismiss_lab_update()
        return None

    async def finish_lab_update(message: Message, tab: str) -> Reply:
        session.finish_lab_update()
        return None

    def require_kernel() -> None:
        """Refuse a run outright when there is no kernel, rather than queue it for nothing."""
        if session.kernel_status == "failed":
            raise OperationError(
                "kernel_unavailable", session.kernel_message or "The Python kernel is not running."
            )

    async def run(message: Message, tab: str) -> Reply:
        require_kernel()
        ids = [session.notebook.get(one).id for one in field(message, "ids", list)]  # reject unknown ids now
        spawn(session.run_cells(ids, "participant"))
        return None

    async def run_above(message: Message, tab: str) -> Reply:
        require_kernel()
        target = session.notebook.get(cell_id(message)).id
        spawn(session.run_above(target, "participant"))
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
        session.answer_input(field(message, "value", str))
        return None

    def code_at_cursor(message: Message) -> tuple[str, int, str | None]:
        # `id`, optional, names the cell being edited: the cells above it are context for static help.
        return field(message, "code", str), field(message, "cursor", int), field(message, "id", str, None)

    async def complete(message: Message, tab: str) -> Reply:
        return await session.editor.complete(*code_at_cursor(message))

    async def inspect(message: Message, tab: str) -> Reply:
        return await session.editor.inspect(*code_at_cursor(message))

    async def locate(message: Message, tab: str) -> Reply:
        return await session.editor.locate(*code_at_cursor(message))

    async def signature(message: Message, tab: str) -> Reply:
        return await session.editor.signature(*code_at_cursor(message))

    async def comm(message: Message, tab: str) -> Reply:
        session.widgets.from_browser(
            field(message, "msg_type", str),
            field(message, "content", dict),
            field(message, "buffers", list, []),
        )
        return None

    async def open_widgets(message: Message, tab: str) -> Reply:
        return {"widgets": session.widgets.open_widgets()}

    async def file_links(message: Message, tab: str) -> Reply:
        """The pages on GitHub of the lab file and the files it lists (or why there are none)."""
        files = session.files
        github = await asyncio.to_thread(github_branch, files.root)
        lab_url = github.url(files.lab_path)
        # Keyed by the path as the lab lists it (as in the snapshot's `files`).
        listed = {path: github.url(files.resolve(path)) for path in session.notebook.settings.files}
        reason = github.reason
        if not reason and (lab_url is None or None in listed.values()):
            reason = f"Files not pushed to {github.branch} yet have no page on GitHub."
        return {
            "lab": {"path": files.display_path(files.lab_path), "github_url": lab_url},
            "files": listed,
            "branch": github.branch,
            "reason": reason,
        }

    async def read_file(message: Message, tab: str) -> Reply:
        # Reading a file can block on a slow disk; keep the event loop free.
        # `if_changed`: the stamp of the copy the page has, to be told only that it is still current.
        path, stamp = field(message, "path", str), field(message, "if_changed", (str, type(None)), None)
        return await asyncio.to_thread(session.read_file, path, stamp)

    operations = [
        set_source, set_form_field, insert_cell, delete_cell, move_cell, resolve_review, keep_all_reviews,
        undo, redo, get_solution, apply_solution, reset_cell, run, run_above, run_all, interrupt, restart,
        input_reply, complete, inspect, locate, signature, comm, open_widgets, file_links, read_file,
        lab_update_changes, dismiss_lab_update, finish_lab_update,
    ]  # fmt: skip
    return {operation.__name__: operation for operation in operations}


def assistant_operations(assistant: Assistant, spawn: Spawn) -> dict[str, Operation]:
    """The operations of the chat panel."""

    async def chat(message: Message, tab: str) -> Reply:
        assistant.send(field(message, "text", str), field(message, "focused", str, None))
        return None

    async def merge_lab_update(message: Message, tab: str) -> Reply:
        await assistant.merge_lab_update()
        return None

    async def assistant_interrupt(message: Message, tab: str) -> Reply:
        await assistant.interrupt()
        return None

    async def assistant_reset(message: Message, tab: str) -> Reply:
        spawn(assistant.reset())
        return None

    async def assistant_models(message: Message, tab: str) -> Reply:
        return {"models": [model.as_json() for model in await available_models()]}

    async def assistant_configure(message: Message, tab: str) -> Reply:
        effort = field(message, "effort", str)
        if effort not in EFFORTS:
            raise OperationError("bad_request", "Missing or invalid field: effort")
        assistant.configure(field(message, "model", str), effort)
        return None

    operations = (
        chat, merge_lab_update, assistant_interrupt, assistant_reset, assistant_models, assistant_configure,
    )  # fmt: skip
    return {operation.__name__: operation for operation in operations}
