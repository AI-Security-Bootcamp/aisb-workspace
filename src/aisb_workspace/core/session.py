"""The live lab: one notebook, one kernel, and everyone watching it.

Every change to the notebook goes through `LabSession`, whether the participant
made it in the browser or the assistant made it with a tool. Each method applies
the change and broadcasts an event. That single path is what keeps the interface
in step with the assistant, and what makes undo, review of the assistant's edits
and autosave possible.
"""

import ast
import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..labfile import CellType, FieldValue, parse_form, parse_lab, serialize_lab, set_field_value
from ..labfile.solutions import replace_definition
from . import outputs
from .clock import Clock, SystemClock
from .debounce import Debounced
from .document import Actor, Cell, Notebook
from .files import LabFiles
from .history import History
from .kernel import Kernel, KernelError, Message
from .lint import Diagnostics, lint
from .widgets import WidgetRelay

Event = dict[str, Any]
Listener = Callable[[Event], None]
Linter = Callable[[Sequence[Cell]], Awaitable[Diagnostics]]

# What undo restores for one cell. Outputs and run state are not part of it.
_CellContent = tuple[str, CellType, str, dict[str, Any], str, bool, str | None]


class CellLocked(PermissionError):
    def __init__(self, cell_id: str):
        super().__init__(f"{cell_id} is an instruction cell and cannot be changed.")


@dataclass(frozen=True)
class Delays:
    """How long to wait for a burst of activity to end before acting on it, in seconds."""

    save: float = 0.8
    lint: float = 0.4
    output: float = 0.05
    remember_outputs: float = 2.0


class LabSession:
    def __init__(
        self,
        notebook: Notebook,
        kernel: Kernel,
        files: LabFiles,
        *,
        clock: Clock | None = None,
        delays: Delays | None = None,
        linter: Linter = lint,
        authoring: bool = False,
    ):
        self.notebook = notebook
        self.kernel = kernel
        self.files = files
        # In authoring mode content authors can change the instructions too.
        self.authoring = authoring
        self.kernel_status = "starting"
        self.kernel_message = ""
        self.diagnostics: Diagnostics = {}
        self._linter = linter
        self.widgets = WidgetRelay(kernel, self.broadcast)
        self._listeners: set[Listener] = set()
        self._history: History[list[_CellContent]] = History(self._content, clock or SystemClock())
        self._runs = 0  # runs started in the current kernel
        # Set once the kernel has finished starting (or failed to), so runs can wait for it.
        self._kernel_settled = asyncio.Event()
        # The `input()` call that is waiting for the participant, as the event that announced it.
        self._input_request: Event | None = None
        self._saved_text = serialize_lab(notebook.to_lab())
        self._pending_output: dict[str, list[outputs.Change]] = {}
        self._lint_task: asyncio.Task[None] | None = None

        delays = delays or Delays()
        self._save_soon = Debounced(delays.save, self.save)
        self._lint_soon = Debounced(delays.lint, self._start_lint)
        self._output_soon = Debounced(delays.output, self._flush_output)
        self._remember_outputs_soon = Debounced(delays.remember_outputs, self._remember_outputs)

        # Exercise cells as they were handed out, for "reset to original".
        handed_out = parse_lab(files.original_lab()).cells
        self._originals = {c.options["exercise"]: c.source for c in handed_out if "exercise" in c.options}
        self._restore_outputs()

        if not authoring:
            for cell in notebook.cells:
                cell.locked = cell.cell_type == "markdown" and not cell.options.get("editable")

    @classmethod
    def open(cls, files: LabFiles, kernel: Kernel, **options: Any) -> "LabSession":
        return cls(Notebook.from_lab(parse_lab(files.read_lab())), kernel, files, **options)

    # ---- lifecycle ----

    async def start(self) -> None:
        """Start the kernel. A failure is reported to the participant, not raised."""
        try:
            await self.kernel.start()
        except KernelError as error:
            self._set_kernel_status("failed", str(error))
            return
        self._set_kernel_status("idle")
        self._start_lint()

    async def close(self) -> None:
        await self.settle()
        await self.kernel.shutdown()

    async def settle(self) -> None:
        """Do everything that is waiting on a timer now: save, lint, send buffered output."""
        self._output_soon.flush()
        self._save_soon.flush()
        self._remember_outputs_soon.flush()
        self._lint_soon.flush()
        if self._lint_task:
            await self._lint_task

    # ---- observers ----

    def subscribe(self, listener: Listener) -> None:
        self._listeners.add(listener)

    def unsubscribe(self, listener: Listener) -> None:
        self._listeners.discard(listener)

    def broadcast(self, event: Event) -> None:
        for listener in list(self._listeners):
            listener(event)

    def snapshot(self) -> dict[str, Any]:
        """Everything a newly connected browser needs to draw the lab."""
        cells = []
        for cell in self.notebook.cells:
            cells.append(
                {
                    **cell.to_json(),
                    "has_solution": self.solution_for(cell.id) is not None,
                    "has_original": cell.exercise in self._originals,
                }
            )
        return {
            "title": self.notebook.settings.title or self.files.lab_path.name,
            "path": self.files.display_path(self.files.lab_path),
            "cells": cells,
            "files": self.listed_files(),
            "kernel": {"status": self.kernel_status, "message": self.kernel_message},
            "diagnostics": self.diagnostics,
            "authoring": self.authoring,
            "can_undo": self._history.can_undo,
            "can_redo": self._history.can_redo,
            "input_request": self._input_request,
        }

    # ---- editing ----

    def set_source(
        self, cell_id: str, source: str, actor: Actor, origin: str | None = None, merge_key: Any = None
    ) -> Cell:
        """Replace a cell's source.

        `origin` names the browser tab that made the edit, so that tab can
        ignore the echo instead of having its editor reset while typing.
        """
        cell = self._editable(cell_id)
        if source == cell.source:
            return cell
        if merge_key is None and actor == "participant":
            merge_key = ("typing", cell_id)  # a burst of keystrokes is one undo step
        self._history.record(merge_key)
        if actor == "assistant" and cell.review_baseline is None:
            cell.review_baseline = cell.source
        cell.source = source
        if cell.review_baseline == cell.source:
            cell.review_baseline = None  # edited back to where it started: nothing to review
        self._broadcast_source(cell, actor, origin)
        self._changed()
        return cell

    def set_form_field(
        self, cell_id: str, name: str, value: FieldValue, actor: Actor, origin: str | None = None
    ) -> Cell:
        """Change one field of a form cell by rewriting its value in the cell's source."""
        cell = self.notebook.get(cell_id)
        updated = set_field_value(cell.source, name, value)
        return self.set_source(cell_id, updated, actor, origin, merge_key=("form", cell_id, name))

    def insert_cell(self, source: str, cell_type: CellType, after: str | None, actor: Actor) -> Cell:
        if after:
            self.notebook.get(after)  # fail before recording history if `after` is unknown
        self._history.record()
        cell = self.notebook.insert(source, cell_type, after)
        if actor == "assistant":
            cell.review_baseline = ""  # the whole cell is new
        self._broadcast_notebook()
        self._changed()
        return cell

    def delete_cell(self, cell_id: str) -> None:
        self._editable(cell_id)
        self._history.record()
        self.notebook.remove(cell_id)
        self._broadcast_notebook()
        self._changed()

    def move_cell(self, cell_id: str, offset: int) -> None:
        self._editable(cell_id)
        self._history.record()
        self.notebook.move(cell_id, offset)
        self._broadcast_notebook()
        self._changed()

    def _editable(self, cell_id: str) -> Cell:
        cell = self.notebook.get(cell_id)
        if cell.locked:
            raise CellLocked(cell_id)
        return cell

    # ---- review of the assistant's edits ----

    def resolve_review(self, cell_id: str, keep: bool) -> None:
        """Accept the assistant's pending edit to a cell, or go back to the version before it."""
        cell = self.notebook.get(cell_id)
        if cell.review_baseline is None:
            return
        self._history.record()
        added_by_assistant = cell.review_baseline == ""
        if keep:
            cell.review_baseline = None
        elif added_by_assistant:
            self.notebook.remove(cell_id)
        else:
            cell.source, cell.review_baseline = cell.review_baseline, None
        if keep or not added_by_assistant:
            self._broadcast_source(cell, "participant", None)
        else:
            self._broadcast_notebook()
        self._changed()

    def keep_all_reviews(self) -> None:
        pending = [cell for cell in self.notebook.cells if cell.review_baseline is not None]
        if not pending:
            return
        self._history.record()
        for cell in pending:
            cell.review_baseline = None
        self._broadcast_notebook()
        self._changed()

    # ---- undo and redo ----

    def undo(self) -> None:
        self._restore(self._history.undo())

    def redo(self) -> None:
        self._restore(self._history.redo())

    def _content(self) -> list[_CellContent]:
        return [
            (c.id, c.cell_type, c.source, dict(c.options), c.title, c.locked, c.review_baseline)
            for c in self.notebook.cells
        ]

    def _restore(self, content: list[_CellContent] | None) -> None:
        if content is None:
            return
        live = {cell.id: cell for cell in self.notebook.cells}
        cells = []
        for cell_id, cell_type, source, options, title, locked, baseline in content:
            # Reuse the live cell where there is one, so its outputs and run state stay.
            cell = live.get(cell_id) or Cell(id=cell_id, cell_type=cell_type, source=source)
            cell.cell_type, cell.source, cell.options, cell.title = cell_type, source, options, title
            cell.locked, cell.review_baseline = locked, baseline
            cells.append(cell)
        self.notebook.cells = cells
        self._broadcast_notebook()
        self._changed()

    # ---- reference solutions ----

    def solution_for(self, cell_id: str) -> str | None:
        """The reference solution for an exercise cell, or None if there is none to show."""
        cell = self.notebook.get(cell_id)
        choice = cell.options.get("solution")
        if cell.exercise is None or choice is False:
            return None
        if isinstance(choice, str):
            try:
                return self.files.read_text(choice).strip("\n")
            except OSError:
                return None
        return self.files.load_solutions(self.notebook.settings.solutions).get(cell.exercise)

    def apply_solution(self, cell_id: str) -> None:
        """Put the reference solution into the cell, in place of the participant's attempt."""
        cell = self.notebook.get(cell_id)
        solution = self.solution_for(cell_id)
        if solution is None or cell.exercise is None:
            return
        if isinstance(cell.options.get("solution"), str):
            # The answer is text (a prompt, say): it goes into the cell's text field.
            form = parse_form(cell.source)
            target = next((f for f in form.fields if f.type in ("text", "string")), None) if form else None
            if target is None:
                return
            updated = set_field_value(cell.source, target.name, solution)
        else:
            updated = replace_definition(cell.source, cell.exercise, solution)
        self.set_source(cell_id, updated, "participant", merge_key=("solution", cell_id))

    # ---- reset to original ----

    def reset_cell(self, cell_id: str) -> None:
        """Put an exercise cell back to how it was handed out."""
        cell = self.notebook.get(cell_id)
        original = self._originals.get(cell.exercise or "")
        if original is not None:
            self.set_source(cell_id, original, "participant", merge_key=("reset", cell_id))

    # ---- running ----

    async def run_cells(self, cell_ids: Sequence[str], actor: Actor) -> bool:
        """Run code cells in order, stopping at the first that fails. True if all ran without error."""
        cells = [cell for cell in map(self.notebook.get, cell_ids) if cell.cell_type == "code"]
        for cell in cells:
            cell.status, cell.run_by = "queued", actor
            self._broadcast_run(cell)
        try:
            for cell in cells:
                if not await self._run(cell):
                    return False
            return True
        finally:
            # Whatever did not get its turn goes back to idle.
            for cell in cells:
                if cell.status == "queued":
                    cell.status = "idle"
                    self._broadcast_run(cell)

    async def run_all(self, actor: Actor) -> bool:
        return await self.run_cells([cell.id for cell in self.notebook.code_cells()], actor)

    async def run_above(self, cell_id: str, actor: Actor) -> bool:
        """Bring the kernel to the state a cell expects, without running the cell itself."""
        return await self.run_cells(self.stale_cells_above(cell_id), actor)

    def stale_cells_above(self, cell_id: str) -> list[str]:
        """The code cells above a cell that must run before it can be trusted to work.

        A cell is up to date if it ran successfully, was not edited since, and
        no cell above it ran more recently. From the first cell that is not,
        everything down to `cell_id` has to run again.
        """
        above = [
            cell for cell in self.notebook.cells[: self.notebook.index(cell_id)] if cell.cell_type == "code"
        ]
        latest_run = -1
        for position, cell in enumerate(above):
            sequence = cell.run_sequence if cell.run_sequence is not None else -1
            if not (cell.is_up_to_date and sequence > latest_run):
                return [stale.id for stale in above[position:]]
            latest_run = sequence
        return []

    async def _run(self, cell: Cell) -> bool:
        # A run requested while the kernel is still starting waits for it.
        await self._kernel_settled.wait()
        if self.kernel_status == "failed":
            return False

        folder = outputs.Folder(cell.outputs)

        def on_start() -> None:
            self._runs += 1
            cell.status, cell.outputs_are_old = "running", False
            cell.outputs.clear()
            cell.executed_source, cell.run_ok, cell.run_sequence = cell.source, None, self._runs
            cell.run_started_at = time.time()
            self._pending_output[cell.id] = [{"kind": "clear"}]
            self._flush_output()
            self._broadcast_run(cell)
            self._set_kernel_status("busy")

        def on_message(message: Message) -> None:
            kind = message["msg_type"]
            if self.widgets.capture(message):
                return  # an Output widget shows this, not the cell
            if kind == "execute_input":
                cell.execution_count = message["content"]["execution_count"]
            elif kind == "input_request":
                self._flush_output()  # show the prompt's context before asking
                content = message["content"]
                self._input_request = {
                    "type": "input_request",
                    "id": cell.id,
                    "prompt": content.get("prompt", ""),
                    "password": content.get("password", False),
                }
                self.broadcast(self._input_request)
            elif kind == "update_display_data":
                # The display being updated may belong to any cell.
                for owner in self.notebook.cells:
                    self._queue_output(owner, outputs.update_display(owner.outputs, message))
            else:
                self._queue_output(cell, folder.apply(message))

        reply: Message = {}
        try:
            reply = await self.kernel.execute(cell.source, on_message, on_start)
        finally:
            # Also reached when the run is abandoned (the assistant's Stop cancels its
            # tool call): the cell must not be left showing "running".
            if cell.status == "running":
                if self._input_request and self._input_request["id"] == cell.id:
                    self._input_request = None
                cell.status = "idle"
                cell.run_ok = reply.get("status") == "ok"
                if self.kernel_status == "busy":  # not if the kernel is restarting or has failed
                    self._set_kernel_status("idle")
                self._flush_output()
                self._broadcast_run(cell)
                self._remember_outputs_soon.trigger()
        return cell.run_ok is True

    def answer_input(self, value: str) -> None:
        """Pass what the participant typed to the `input()` call that is waiting."""
        if self._input_request is not None:
            self._input_request = None
            self.kernel.send_input(value)

    async def interrupt(self) -> None:
        await self.kernel.interrupt()

    async def restart_kernel(self) -> None:
        self._set_kernel_status("restarting")
        try:
            await self.kernel.restart()
        except KernelError as error:
            self._set_kernel_status("failed", str(error))
            return
        self._runs, self._input_request = 0, None
        self.widgets.reset()
        self._pending_output.clear()
        for cell in self.notebook.cells:
            cell.forget_run()
        self._set_kernel_status("idle")
        self._broadcast_notebook()
        self._remember_outputs_soon.trigger()

    # ---- editor help, answered from the live kernel ----

    async def complete(self, code: str, cursor: int) -> dict[str, Any]:
        try:
            reply = await self.kernel.complete(code, cursor)
        except TimeoutError:  # the kernel is busy running a cell
            return {"matches": [], "types": [], "start": cursor, "end": cursor}
        types = reply.get("metadata", {}).get("_jupyter_types_experimental", [])
        return {
            "matches": reply.get("matches", []),
            "types": [entry.get("type") for entry in types],
            "start": reply.get("cursor_start"),
            "end": reply.get("cursor_end"),
        }

    async def inspect(self, code: str, cursor: int) -> dict[str, Any]:
        try:
            reply = await self.kernel.inspect(code, cursor)
        except TimeoutError:
            return {"found": False}
        return {"found": reply.get("found", False), "text": reply.get("data", {}).get("text/plain", "")}

    async def locate(self, code: str, cursor: int) -> dict[str, Any]:
        """Where the name under the cursor is defined: {"path", "line"}, or {} if that is not a file.

        This is what lets a participant open the source of a helper or a test
        straight from the code that uses it.
        """
        name = _dotted_name_at(code, cursor)
        if name is None:
            return {}
        # Look through decorators: a decorated test should open at the test, not at the wrapper.
        inspect = "__import__('inspect')"
        target = f"{inspect}.unwrap({name})"
        try:
            found = await self.kernel.evaluate(
                {
                    "path": f"{inspect}.getsourcefile({target})",
                    "line": f"{inspect}.getsourcelines({target})[1]",
                }
            )
        except TimeoutError:  # the kernel is busy running a cell
            return {}
        try:
            path, line = ast.literal_eval(found["path"] or "None"), int(found["line"] or 0)
        except (ValueError, SyntaxError):
            return {}
        if not isinstance(path, str) or not Path(path).is_file():
            return {}  # defined in the lab itself, or built in
        return {"path": path, "line": line}

    # ---- files around the lab ----

    def listed_files(self) -> list[dict[str, str]]:
        """The files the lab's author points participants to."""
        return [
            {"path": path, "name": self.files.display_path(self.files.resolve(path))}
            for path in self.notebook.settings.files
        ]

    def read_file(self, path: str) -> dict[str, str]:
        return {"name": self.files.display_path(self.files.resolve(path)), "text": self.files.read_text(path)}

    # ---- outputs across restarts of Workspace ----

    def _remember_outputs(self) -> None:
        """Save the outputs, so they are still there when Workspace is started again."""
        remembered = [
            {"position": position, "source": cell.executed_source or cell.source, "outputs": cell.outputs}
            for position, cell in enumerate(self.notebook.cells)
            if cell.outputs
        ]
        self.files.write_state("outputs", remembered)

    def _restore_outputs(self) -> None:
        """Show the outputs of an earlier run for cells that have not changed since."""
        for entry in self.files.read_state("outputs") or []:
            position = entry["position"]
            cell = self.notebook.cells[position] if position < len(self.notebook.cells) else None
            if cell and cell.cell_type == "code" and cell.source == entry["source"]:
                cell.outputs = [output for output in map(_without_live_parts, entry["outputs"]) if output]
                cell.outputs_are_old = bool(cell.outputs)

    # ---- saving and linting ----

    def save(self) -> None:
        text = serialize_lab(self.notebook.to_lab())
        if text != self._saved_text:
            self.files.write_lab(text)
            self._saved_text = text
            self.broadcast({"type": "saved"})

    def _changed(self) -> None:
        """Follow-up work after any edit, once the burst of edits is over."""
        self._save_soon.trigger()
        self._lint_soon.trigger()

    def _start_lint(self) -> None:
        async def run() -> None:
            diagnostics = await self._linter(self.notebook.cells)
            if diagnostics != self.diagnostics:
                self.diagnostics = diagnostics
                self.broadcast({"type": "diagnostics", "diagnostics": diagnostics})

        self._lint_task = asyncio.ensure_future(run())

    async def lint_now(self) -> Diagnostics:
        """Lint without waiting for the timer (the assistant checks its edits this way)."""
        self._lint_soon.flush()
        self._start_lint()
        assert self._lint_task is not None
        await self._lint_task
        return self.diagnostics

    # ---- events ----

    def _broadcast_notebook(self) -> None:
        self.broadcast({"type": "notebook", **self.snapshot()})

    def _broadcast_source(self, cell: Cell, actor: Actor, origin: str | None) -> None:
        form = parse_form(cell.source) if cell.cell_type == "code" else None
        self.broadcast(
            {
                "type": "cell_source",
                "id": cell.id,
                "source": cell.source,
                "review_baseline": cell.review_baseline,
                "form": form.to_json() if form else None,
                "actor": actor,
                "origin": origin,
                "can_undo": self._history.can_undo,
                "can_redo": self._history.can_redo,
            }
        )

    def _broadcast_run(self, cell: Cell) -> None:
        self.broadcast(
            {
                "type": "cell_run",
                "id": cell.id,
                "status": cell.status,
                "execution_count": cell.execution_count,
                "executed_source": cell.executed_source,
                "run_ok": cell.run_ok,
                "run_by": cell.run_by,
                "run_started_at": cell.run_started_at,
            }
        )

    def _queue_output(self, cell: Cell, changes: list[outputs.Change]) -> None:
        """Buffer output changes briefly: a print loop becomes a few updates per second."""
        if changes:
            self._pending_output.setdefault(cell.id, []).extend(changes)
            self._output_soon.trigger()

    def _flush_output(self) -> None:
        pending, self._pending_output = self._pending_output, {}
        for cell_id, changes in pending.items():
            self.broadcast({"type": "cell_output", "id": cell_id, "changes": _merge_text_changes(changes)})

    def _set_kernel_status(self, status: str, message: str = "") -> None:
        self.kernel_status, self.kernel_message = status, message
        if status in ("starting", "restarting"):
            self._kernel_settled.clear()
        else:
            self._kernel_settled.set()
        self.broadcast({"type": "kernel", "status": status, "message": message})


_NAME_CHARACTERS = re.compile(r"[\w.]*")


def _dotted_name_at(code: str, cursor: int) -> str | None:
    """The identifier, with any `module.` prefix, that the cursor is on."""
    start = cursor - len(_NAME_CHARACTERS.match(code[:cursor][::-1]).group(0))  # type: ignore[union-attr]
    end = cursor + len(re.match(r"\w*", code[cursor:]).group(0))  # type: ignore[union-attr]
    name = code[start:end].strip(".")
    is_name = bool(name) and all(part.isidentifier() for part in name.split("."))
    return name if is_name else None


_WIDGET_VIEW = "application/vnd.jupyter.widget-view+json"


def _without_live_parts(output: outputs.Output) -> outputs.Output | None:
    """An old output minus what needs the kernel that made it; None if nothing is left.

    A widget's view cannot be shown without its model in the kernel, so only
    the widget's text form survives a restart.
    """
    data = output.get("data")
    if data is None or _WIDGET_VIEW not in data:
        return output
    remaining = {mime: value for mime, value in data.items() if mime != _WIDGET_VIEW}
    return {**output, "data": remaining} if remaining else None


def _merge_text_changes(changes: list[outputs.Change]) -> list[outputs.Change]:
    """Join consecutive pieces of text for the same stream output into one change."""
    merged: list[outputs.Change] = []
    for change in changes:
        last = merged[-1] if merged else None
        if last and last["kind"] == change["kind"] == "append_text" and last["index"] == change["index"]:
            merged[-1] = {**last, "text": last["text"] + change["text"]}
        else:
            merged.append(change)
    return merged
