"""The live lab: one notebook, one kernel, and everyone watching it.

Every change to the notebook goes through `LabSession`, whether the participant
made it in the browser or the assistant made it with a tool. Each method applies
the change and broadcasts an event. That single path is what keeps the interface
in step with the assistant, and what makes undo, review of the assistant's edits
and autosave possible.

Other programs (an editor, an agent, git) may change the lab file too: the
session follows the file and merges such changes in (`check_lab_file`).

Running code is delegated to `CellRunner`, and editor help to `EditorHelp`.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import watchfiles

from ..labfile import (
    CellType,
    FieldValue,
    LabCell,
    LabFile,
    LabFileError,
    copied,
    is_broken_form,
    parse_form,
    parse_lab,
    retitled,
    serialize_lab,
    set_field_value,
    stored_source,
)
from ..labfile.solutions import NoPlaceForSolution, replace_definition
from . import outputs
from .answers import version_of
from .clock import Clock, SystemClock
from .debounce import Debounced
from .document import Actor, Cell, Notebook, ReviewBy
from .editor_help import EditorHelp
from .files import LabChangedOutside, LabFiles
from .history import History
from .kernel import Kernel, KernelError
from .lab_updates import LabUpdate, LabUpdates
from .lint import Diagnostics, lint
from .merge import rebase
from .reload import Reload, merge, same_cells
from .runner import CellRunner, KernelState, RunResult
from .static_help import StaticHelp
from .views import Views
from .widgets import WidgetRelay

log = logging.getLogger(__name__)

Event = dict[str, Any]
Listener = Callable[[Event], None]
Linter = Callable[[Sequence[Cell]], Awaitable[Diagnostics]]

# What undo restores for one cell. Outputs and run state are not part of it.
_CellContent = tuple[str, CellType, str, dict[str, Any], str, bool, str | None, ReviewBy | None, bool]

_KERNEL_DIED = (
    "The Python kernel stopped unexpectedly; it may have run out of memory. "
    "Restart it to continue. Variables are lost, so cells need to be run again."
)


class CellLocked(PermissionError):
    def __init__(self, cell_id: str):
        super().__init__(f"{cell_id} is an instruction cell and cannot be changed.")


class EditConflict(ValueError):
    """An edit changed the same text as an edit that reached the server first; that one is kept."""


class SolutionNotPlaced(ValueError):
    """The cell has no definition for the reference solution to take the place of."""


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
        static_help: StaticHelp | None = None,
        environment: Path | None = None,
    ):
        self.notebook = notebook
        self.kernel = kernel
        self.files = files
        # In authoring mode content authors can change the instructions too.
        self.authoring = authoring
        # The virtual environment the lab's code runs in, if any: the terminal starts in it too.
        self.environment = environment
        self.diagnostics: Diagnostics = {}
        # Why the lab is not being saved at the moment; empty when it is.
        self.save_problem = ""
        # Why saving is paused because the lab file is gone or not a lab; empty when it is not.
        self._file_problem = ""
        self._linter = linter
        self._listeners: set[Listener] = set()
        self._history: History[list[_CellContent]] = History(self._content, clock or SystemClock())
        self._saved_text = serialize_lab(notebook.to_lab())
        self._lint_task: asyncio.Task[None] | None = None
        self._lints_started = 0
        self._kernel_lifecycle = asyncio.Lock()  # one start or restart at a time
        # Set by close(): a start that had not begun by then brings no kernel up.
        self._closed = False

        delays = delays or Delays()
        self._save_soon = Debounced(delays.save, self.save)
        self._lint_soon = Debounced(delays.lint, self._start_lint)
        self._remember_outputs_soon = Debounced(delays.remember_outputs, self._remember_outputs)

        self.kernel_state = KernelState(self.broadcast)
        self.widgets = WidgetRelay(kernel, self.broadcast)
        self.editor = EditorHelp(kernel, self.kernel_state, static_help, self._code_cells_above)
        self._runner = CellRunner(
            notebook,
            kernel,
            self.widgets,
            self.kernel_state,
            self.broadcast,
            on_finished=self._remember_outputs_soon.trigger,
            is_as_handed_out=lambda cell: cell.executed_source == self._originals().get(cell.exercise or ""),
            output_delay=delays.output,
        )
        kernel.on_death = self._kernel_died

        # The pages the assistant made for this lab.
        self.views = Views(files, self.broadcast)
        self.updates = LabUpdates(files)
        # An update of the handed-out lab that the participant has not merged or put off.
        self.lab_update: LabUpdate | None = None
        self._restore_outputs()
        self._restore_reviews()

        self._lock_instructions()

    @classmethod
    def open(cls, files: LabFiles, kernel: Kernel, **options: Any) -> "LabSession":
        return cls(Notebook.from_lab(parse_lab(files.read_lab())), kernel, files, **options)

    # ---- lifecycle ----

    async def start(self) -> None:
        """Start the kernel. A failure is reported to the participant, not raised."""
        async with self._kernel_lifecycle:
            if self._closed:
                return
            await self._bring_kernel_up(self.kernel.start)
        self._start_lint()
        self.check_lab_update()

    async def restart_kernel(self) -> None:
        """Replace the kernel with a fresh one. A restart requested during a restart is ignored."""
        if self._kernel_lifecycle.locked():
            return
        async with self._kernel_lifecycle:
            self.kernel_state.set("restarting")
            self._runner.forget()
            self.widgets.reset()
            await self._bring_kernel_up(self.kernel.restart)
            for cell in self.notebook.cells:
                cell.forget_run()
            self._broadcast_notebook()
            self._remember_outputs_soon.trigger()
            self.check_lab_update()  # with a new Python, changed helper files are loaded afresh

    async def _bring_kernel_up(self, bring_up: Callable[[], Awaitable[None]]) -> None:
        self.updates.python_started()
        try:
            await bring_up()
        except KernelError as error:
            self.kernel_state.set("failed", str(error))
        except Exception as error:
            log.exception("The kernel could not be started")
            self.kernel_state.set("failed", f"The Python kernel could not be started: {error}")
        else:
            self.kernel_state.set("idle")

    def _kernel_died(self) -> None:
        self.kernel_state.set("failed", _KERNEL_DIED)

    async def close(self) -> None:
        try:
            await self.settle()
            self._keep_unsaved()
            self._remember_reviews()
            self._remember_outputs()  # also for cells edited since the last run
            self.editor.close()
        finally:
            # The kernel must not outlive its lab, whatever failed above: it may hold a model in
            # memory. A start or restart in progress is waited for, so its kernel is stopped too.
            async with self._kernel_lifecycle:
                self._closed = True
                await self.kernel.shutdown()

    def _keep_unsaved(self) -> None:
        """Write what is on screen to the lab's state folder if the lab file does not hold it.

        Saving pauses while the file is gone or not a lab, and can fail; closing the lab
        (opening another, stopping Workspace) must not drop what was typed meanwhile.
        """
        text = serialize_lab(self.notebook.to_lab())
        if text == self._saved_text:
            return
        try:
            path = self.files.keep_aside(text)
        except (OSError, ValueError):
            log.exception("The unsaved lab could not be kept either")
            return
        log.warning("%s was not saved; what was on screen is kept in %s", self.files.lab_path, path)

    async def settle(self) -> None:
        """Do everything that is waiting on a timer now: save, lint, send buffered output."""
        self._runner.flush_output()
        self._save_soon.flush()
        self._remember_outputs_soon.flush()
        self._lint_soon.flush()
        if self._lint_task:
            await self._lint_task

    @property
    def kernel_status(self) -> str:
        return self.kernel_state.status

    @property
    def kernel_message(self) -> str:
        return self.kernel_state.message

    def _code_cells_above(self, cell_id: str | None) -> list[str]:
        """The code cells above `cell_id` (all of them if it is not a cell), for the editor's static help."""
        sources = []
        for cell in self.notebook.cells:
            if cell.id == cell_id:
                break
            if cell.cell_type == "code":
                sources.append(cell.source)
        return sources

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
        # Output waiting to be sent is already in the cells: send it first, or a browser
        # that gets both this snapshot and that output afterwards would show it twice.
        self._runner.flush_output()
        solutions = self._solutions()
        originals = self._originals()
        cells = []
        for cell in self.notebook.cells:
            cells.append(
                {
                    **cell.to_json(),
                    "has_solution": self._solution_of(cell, solutions) is not None,
                    "has_original": cell.exercise in originals,
                }
            )
        return {
            "title": self.notebook.settings.title or self.files.lab_path.name,
            "path": self.files.display_path(self.files.lab_path),
            "cells": cells,
            "files": self.listed_files(),
            "views": self.views.to_json(),
            "kernel": {"status": self.kernel_status, "message": self.kernel_message},
            "diagnostics": self.diagnostics,
            "authoring": self.authoring,
            "can_undo": self._history.can_undo,
            "can_redo": self._history.can_redo,
            "input_request": self._runner.input_request,
            "save_problem": self.save_problem,
            "environment": self.files.display_path(self.environment) if self.environment else "",
            "lab_update": self.lab_update.to_json() if self.lab_update else None,
        }

    # ---- editing ----

    def set_source(
        self,
        cell_id: str,
        source: str,
        actor: Actor,
        origin: str | None = None,
        merge_key: Any = None,
        base: str | None = None,
    ) -> Cell:
        """Replace a cell's source.

        `origin` names the browser tab that made the edit, so that tab can
        ignore the echo instead of having its editor reset while typing.
        `base` is the source the edit was made from: if someone else changed
        the cell since, the edit is merged into their version rather than
        replacing it (see merge.py). Where both changed the same text, the edit
        that arrived first is kept and this one is refused with EditConflict:
        the page that sent it has already offered its author their text back.
        """
        cell = self._editable(cell_id)
        if base is not None and base != cell.source:
            merged = rebase(base, source, cell.source)
            if merged is None:
                raise EditConflict(
                    f"{cell_id} was changed at the same place by another edit, which was kept."
                )
            source = merged
        if source == cell.source:
            return cell
        if merge_key is None and actor == "participant":
            merge_key = ("typing", cell_id)  # a burst of keystrokes is one undo step
        self._history.record(merge_key)
        if actor == "assistant":
            cell.start_review("assistant")
        cell.source = source
        if cell.review_baseline == cell.source and not cell.review_added:
            cell.end_review()  # edited back to where it started: nothing to review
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
        if cell_type == "markdown" and not self.authoring:
            # Mark it as the participant's own text, or it would come back as a
            # locked instruction cell the next time the lab is opened.
            cell.options["editable"] = True
        if actor == "assistant":
            cell.review_baseline, cell.review_by, cell.review_added = (
                "",
                "assistant",
                True,
            )  # the whole cell is new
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

    def _lock_instructions(self) -> None:
        """Instruction cells that came with the lab cannot be changed, outside authoring mode."""
        if not self.authoring:
            for cell in self.notebook.cells:
                cell.locked = cell.cell_type == "markdown" and not cell.options.get("editable")

    def _editable(self, cell_id: str) -> Cell:
        cell = self.notebook.get(cell_id)
        if cell.locked:
            raise CellLocked(cell_id)
        return cell

    # ---- review of the assistant's edits ----

    def resolve_review(self, cell_id: str, keep: bool) -> None:
        """Keep a change that awaits review (by the assistant, or from outside), or go back to before it."""
        cell = self.notebook.get(cell_id)
        if cell.review_baseline is None:
            return
        self._history.record()
        if not keep and cell.review_added:
            self.notebook.remove(cell_id)
            self._broadcast_notebook()
        else:
            if not keep:
                cell.source = cell.review_baseline
            cell.end_review()
            self._broadcast_source(cell, "participant", None)
        self._changed()

    def keep_all_reviews(self) -> None:
        pending = [cell for cell in self.notebook.cells if cell.review_baseline is not None]
        if not pending:
            return
        self._history.record()
        for cell in pending:
            cell.end_review()
        self._broadcast_notebook()
        self._changed()

    # ---- undo and redo ----

    def undo(self, by: str | None = None) -> None:
        """Undo the last change to the lab, whoever made it; `by` is the tab that asked, for the others."""
        self._restore(self._history.undo(), "undo", by)

    def redo(self, by: str | None = None) -> None:
        self._restore(self._history.redo(), "redo", by)

    def _content(self) -> list[_CellContent]:
        return [
            (
                c.id,
                c.cell_type,
                c.source,
                dict(c.options),
                c.title,
                c.locked,
                c.review_baseline,
                c.review_by,
                c.review_added,
            )
            for c in self.notebook.cells
        ]

    def _restore(self, content: list[_CellContent] | None, direction: str, by: str | None) -> None:
        if content is None:
            return
        before = {entry[0]: entry for entry in self._content()}
        live = {cell.id: cell for cell in self.notebook.cells}
        running = self._runner.running
        if running is not None:
            live.setdefault(running.id, running)  # deleted while it runs: undo brings back its run
        cells = []
        for cell_id, cell_type, source, options, title, locked, baseline, review_by, added in content:
            # Reuse the live cell where there is one, so its outputs and run state stay.
            cell = live.get(cell_id) or Cell(id=cell_id, cell_type=cell_type, source=source)
            cell.cell_type, cell.source, cell.options, cell.title = cell_type, source, options, title
            cell.locked, cell.review_baseline = locked, baseline
            cell.review_by, cell.review_added = review_by, added
            cells.append(cell)
        self.notebook.cells = cells
        self._broadcast_notebook()
        # Everyone is told what changed: with two people in one lab, an undo may undo the other's edit.
        after = {entry[0]: entry for entry in content}
        self.broadcast(
            {
                "type": "undone",
                "direction": direction,
                "by": by,
                "changed": [
                    cell_id for cell_id in after if cell_id in before and before[cell_id] != after[cell_id]
                ],
                "added": [cell_id for cell_id in after if cell_id not in before],
                "removed": sum(1 for cell_id in before if cell_id not in after),
            }
        )
        self._changed()

    # ---- copies ----

    def copy_to(self, path: Path, title: str) -> None:
        """Write the lab as it is on screen (typing not saved yet included) to a new file, under `title`.

        Raises FileExistsError if there is one already. The copy's header comes along, so it is a
        copy of the same handed-out lab.
        """
        text = serialize_lab(self.notebook.to_lab())
        if self.notebook.settings.copied_from is None:  # the handed-out lab itself is open (authoring)
            text = copied(text, self.files.lab_path.name, version_of(self.files.lab_path))
        with path.open("x", encoding="utf-8") as file:
            file.write(retitled(text, title))

    # ---- reference solutions ----

    def solution_for(self, cell_id: str) -> str | None:
        """The reference solution for an exercise cell, or None if there is none to show."""
        return self._solution_of(self.notebook.get(cell_id), self._solutions())

    def _solutions(self) -> dict[str, str]:
        return self.files.load_solutions(self.notebook.settings.solutions)

    def _solution_of(self, cell: Cell, solutions: dict[str, str]) -> str | None:
        choice = cell.options.get("solution")
        if cell.exercise is None or choice is False:
            return None
        if isinstance(choice, str):
            try:
                return self.files.read_text(choice).strip("\n")
            except OSError:
                return None
        return solutions.get(cell.exercise)

    def apply_solution(self, cell_id: str) -> None:
        """Put the reference solution into the cell, in place of the participant's attempt.

        Raises SolutionNotPlaced, changing nothing, unless the parser shows exactly what to
        replace (see `replace_definition`).
        """
        cell = self.notebook.get(cell_id)
        solution = self.solution_for(cell_id)
        if solution is None or cell.exercise is None:
            return
        if isinstance(cell.options.get("solution"), str):
            # The answer is text (a prompt, say): it goes into the cell's text field.
            form = parse_form(cell.source)
            target = next((f for f in form.fields if f.type in ("text", "string")), None) if form else None
            if target is None:
                raise SolutionNotPlaced(
                    "This cell has no text field for the reference answer. Copy it and put it in yourself."
                )
            updated = set_field_value(cell.source, target.name, solution)
        else:
            try:
                updated = replace_definition(cell.source, cell.exercise, solution)
            except NoPlaceForSolution as reason:
                raise SolutionNotPlaced(
                    f"The solution was not put in the cell: {reason}. Copy it and put it in yourself."
                ) from reason
        self.set_source(cell_id, updated, "participant", merge_key=("solution", cell_id))

    # ---- reset to original ----

    def _originals(self) -> dict[str, str]:
        return self.files.original_exercises(self.notebook.settings)

    def reset_cell(self, cell_id: str) -> None:
        """Put an exercise cell back to how the handed-out lab has it now."""
        cell = self.notebook.get(cell_id)
        original = self._originals().get(cell.exercise or "")
        if original is not None:
            self.set_source(cell_id, original, "participant", merge_key=("reset", cell_id))

    # ---- running ----

    async def run_cells(self, cell_ids: Sequence[str], actor: Actor) -> bool:
        """Run code cells in order, stopping at the first that fails. True if all ran without error."""
        return await self._runner.run_in_order([self.notebook.get(cell_id) for cell_id in cell_ids], actor)

    async def run_cell(self, cell_id: str, actor: Actor, time_limit: float | None = None) -> RunResult:
        """Run one cell; with `time_limit`, interrupt it if it runs for longer than that."""
        return await self._runner.run(self.notebook.get(cell_id), actor, time_limit)

    async def run_all(self, actor: Actor) -> bool:
        return await self._runner.run_in_order(self.notebook.code_cells(), actor)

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

    def answer_input(self, value: str) -> None:
        """Pass what the participant typed to the `input()` call that is waiting."""
        self._runner.answer_input(value)

    async def interrupt(self, only: Actor | None = None) -> None:
        """Stop the running cell and drop queued runs; with `only`, just that actor's running cell."""
        await self._runner.interrupt(only)

    # ---- files around the lab ----

    def listed_files(self) -> list[dict[str, str]]:
        """The files the lab's author points participants to."""
        return [
            {"path": path, "name": self.files.display_path(self.files.resolve(path))}
            for path in self.notebook.settings.files
        ]

    def read_file(self, path: str, if_changed: str | None = None) -> dict[str, Any]:
        """A file for the viewer: its name, text and stamp; only `unchanged` if `if_changed` is its stamp."""
        # Taken before the read: a change in between makes the next stamp differ, and is read then.
        stamp = self.files.stamp(path)
        if stamp == if_changed:
            return {"unchanged": True}
        name = self.files.display_path(self.files.resolve(path))
        return {"name": name, "text": self.files.read_text(path), "stamp": stamp}

    # ---- outputs and progress across restarts of Workspace ----

    def _remember_outputs(self) -> None:
        """Save the outputs and the progress, so they are still there when Workspace is started again."""
        remembered = [
            {"source": _source_of_outputs(cell), "outputs": cell.outputs}
            for cell in self.notebook.cells
            if cell.outputs
        ]
        ran = [cell for cell in self.notebook.code_cells() if cell.has_run]
        progress = {
            "run": [stored_source("code", cell.source) for cell in ran],
            "worked": [stored_source("code", cell.worked_source) for cell in ran if cell.worked_source],
        }
        try:
            self.files.write_state("outputs", remembered)
            self.files.write_state("progress", progress)
        except OSError:  # a full disk, say: the outputs are still on screen, just not kept
            log.exception("The outputs could not be kept")

    def _restore_outputs(self) -> None:
        """Show the outputs and the progress of an earlier run for cells that have not changed since."""
        progress = self.files.read_state("progress")
        if isinstance(progress, dict):
            for cell in self.notebook.code_cells():
                cell.has_run = cell.source in progress.get("run", [])
                cell.worked_source = cell.source if cell.source in progress.get("worked", []) else None
        try:
            remembered = [
                (entry["source"], entry["outputs"]) for entry in self.files.read_state("outputs") or []
            ]
        except (TypeError, KeyError):
            return  # not a state file we understand; start without old outputs
        for cell in self.notebook.code_cells():
            # Cells are matched by their code, so inserting or moving cells loses nothing.
            match = next(
                (entry for entry in remembered if stored_source("code", entry[0]) == cell.source), None
            )
            if match is not None:
                remembered.remove(match)
                cell.outputs = [output for output in map(_without_live_parts, match[1]) if output]
                cell.outputs_are_old = bool(cell.outputs)
                cell.old_outputs_source = cell.source if cell.outputs else None

    # ---- reviews across lab switches and restarts ----

    def _remember_reviews(self) -> None:
        """Save the reviews not yet kept or reverted: the lab file has the changes, not the review."""
        pending = [
            {
                "source": stored_source(cell.cell_type, cell.source),  # as the lab file has it
                "baseline": cell.review_baseline,
                "by": cell.review_by,
                "added": cell.review_added,
            }
            for cell in self.notebook.cells
            if cell.review_baseline is not None
        ]
        try:
            self.files.write_state("reviews", pending)
        except OSError:
            log.exception("The pending reviews could not be kept")

    def _restore_reviews(self) -> None:
        """Mark again the cells whose changes were still under review when the lab was last closed."""
        try:
            pending = [
                (entry["source"], entry["baseline"], entry["by"], entry["added"])
                for entry in self.files.read_state("reviews") or []
            ]
        except (TypeError, KeyError):
            return  # not a state file we understand; start without them
        for cell in self.notebook.cells:
            # Matched by the changed text: a cell the file no longer has, or has changed, is not marked.
            match = next((entry for entry in pending if entry[0] == cell.source), None)
            if match is not None:
                pending.remove(match)
                cell.review_baseline, cell.review_by, cell.review_added = match[1], match[2], match[3]

    # ---- the lab file, changed by another program ----

    async def follow_lab_file(self) -> None:
        """Watch the lab file and take in what other programs write to it. Runs until cancelled."""
        # The folder, not the file: editors and git replace a file rather than write into it,
        # and a watch on the file itself would end with the old one.
        async for changes in watchfiles.awatch(self.files.folder, recursive=False, debounce=200):
            changed = {Path(path) for _, path in changes}
            if self.files.lab_path in changed:
                self.check_lab_file()
            if self.updates.handed_out(self.notebook.settings) in changed:
                self.check_lab_update()

    def check_lab_file(self) -> None:
        """Take in the lab file as another program (an editor, an agent, git) left it, if it changed.

        The change is merged cell by cell (see reload.py) as one undo step, and
        every cell it touched is put under review, so nothing changes unseen. If
        the file is gone or cannot be read as a lab, what is on screen stays and
        saving pauses until the file is a lab again.
        """
        name = self.files.display_path(self.files.lab_path)
        try:
            text = self.files.peek_lab()
        except FileNotFoundError:
            self._pause_saving(
                f"The lab file {name} is gone (renamed, deleted, or not on this git branch). "
                "Workspace keeps what is on screen, and saves again once the file is back."
            )
            return
        except (OSError, UnicodeDecodeError) as error:
            self._pause_saving(
                f"The lab file {name} cannot be read ({error}). Workspace keeps what is on screen."
            )
            return
        if text == self.files.known_text:
            self._resume_saving()
            return
        try:
            lab = parse_lab(text)
        except LabFileError as error:
            self._pause_saving(
                f"The lab file {name} was changed outside Workspace and is not a valid lab: {error} "
                "Workspace keeps what is on screen, and takes in the file once it is valid again."
            )
            return
        self._take_in(lab, text)

    def _take_in(self, lab: LabFile, text: str) -> None:
        try:
            base = parse_lab(self.files.known_text).cells
        except LabFileError:
            base = []  # cannot happen for a file Workspace read or wrote; merge as all new
        reload = Reload(cells=self.notebook.cells)
        if not same_cells(lab.cells, self.notebook.cells):
            self._history.record()  # one undo step for the whole change
            reload = merge(base, lab.cells, self.notebook.cells, self._new_cell_from)
        self.notebook.cells = reload.cells
        self.notebook.adopt_header(lab)
        self._lock_instructions()
        self.files.adopt(text)
        self._file_problem = self.save_problem = ""
        # Unless something typed here is still to be saved, the file is left as the other
        # program wrote it: saving now would only reformat it under that program.
        merged = serialize_lab(self.notebook.to_lab())
        in_sync = merged == serialize_lab(lab)
        if in_sync:
            self._saved_text = merged
        self._broadcast_notebook()
        if in_sync:
            self.broadcast({"type": "saved"})  # the file holds what is on screen
        if reload.anything:
            self.broadcast(_reload_event(reload))
        self._changed()
        self.check_lab_update()  # the header says which version of the lab is merged

    def _new_cell_from(self, lab_cell: LabCell) -> Cell:
        cell = self.notebook.new_cell(lab_cell.cell_type, lab_cell.source)
        cell.options, cell.title = dict(lab_cell.options), lab_cell.title
        return cell

    # ---- updates of the handed-out lab ----

    def check_lab_update(self) -> None:
        """Look whether the handed-out lab was updated, and tell the participant if that changed."""
        update = self.updates.pending(self.notebook.settings)
        if update != self.lab_update:
            self.lab_update = update
            self.broadcast({"type": "lab_update", "lab_update": update.to_json() if update else None})

    def lab_update_changes(self) -> tuple[str | None, str]:
        """What the update changed: the handed-out lab before (None if git does not have it) and now."""
        return self.updates.texts(self.notebook.settings)

    def dismiss_lab_update(self) -> None:
        """Hide the notice until the next update."""
        if self.lab_update:
            self.updates.dismiss(self.lab_update.version)
            self.check_lab_update()

    def finish_lab_update(self) -> None:
        """The participant merged the update by hand: bring the header up to date too."""
        if self.lab_update is None:
            return
        text = self.updates.merged_by_hand(
            serialize_lab(self.notebook.to_lab()), self.notebook.settings, self.lab_update.version
        )
        self.notebook.adopt_header(parse_lab(text))
        self._changed()
        self.check_lab_update()

    def _pause_saving(self, message: str) -> None:
        self._file_problem = message
        self._report_save_problem(message)

    def _resume_saving(self) -> None:
        """The file is back as Workspace knows it: save again (anything typed meanwhile, too)."""
        if not self._file_problem:
            return
        self._file_problem = self.save_problem = ""
        self._broadcast_notebook()
        self._changed()

    # ---- saving and linting ----

    def save(self) -> None:
        """Write the lab to its file, unless it is unchanged or the file is not a lab just now."""
        if self._file_problem:
            return  # resumes when the file is a lab again (check_lab_file)
        text = serialize_lab(self.notebook.to_lab())
        if text == self._saved_text:
            return
        try:
            self.files.write_lab(text)
        except LabChangedOutside:
            # Another program wrote the file since Workspace last did, and the watcher has not
            # caught up yet. Overwriting would destroy that: take it in first, then save the rest.
            self.check_lab_file()
            self._save_soon.trigger()
        except (OSError, ValueError) as error:  # ValueError: text the file's encoding cannot hold
            self._report_save_problem(f"The lab could not be saved: {error}")
        else:
            self._saved_text = text
            self.save_problem = ""
            self.broadcast({"type": "saved"})
            self._remember_reviews()  # the file now holds the changes they are about

    def _report_save_problem(self, message: str) -> None:
        if message != self.save_problem:
            self.save_problem = message
            self.broadcast({"type": "save_failed", "message": message})

    def _changed(self) -> None:
        """Follow-up work after any edit, once the burst of edits is over."""
        self._save_soon.trigger()
        self._lint_soon.trigger()

    def _start_lint(self) -> None:
        self._lints_started += 1
        number = self._lints_started

        async def run() -> None:
            diagnostics = await self._linter(self.notebook.cells)
            # A slower, older lint must not overwrite the findings of a newer one.
            if number == self._lints_started and diagnostics != self.diagnostics:
                self.diagnostics = diagnostics
                self.broadcast({"type": "diagnostics", "diagnostics": diagnostics})

        self._lint_task = asyncio.ensure_future(run())

    async def lint_now(self) -> Diagnostics:
        """Lint without waiting for the timer (the assistant checks its edits this way)."""
        self._lint_soon.cancel()
        self._start_lint()
        assert self._lint_task is not None
        await self._lint_task
        return self.diagnostics

    # ---- events ----

    def _broadcast_notebook(self) -> None:
        # Every change to which cells there are ends here, so this is where a running cell
        # that was removed gets interrupted.
        self._runner.cells_changed()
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
                "form_broken": cell.cell_type == "code" and is_broken_form(cell.source),
                "actor": actor,
                "origin": origin,
                "can_undo": self._history.can_undo,
                "can_redo": self._history.can_redo,
            }
        )


def _reload_event(reload: Reload) -> Event:
    """What the participant is told about a change to the lab file from outside Workspace."""
    return {
        "type": "lab_reloaded",
        "changed": reload.changed,
        "added": reload.added,
        "removed": reload.removed,
        "conflicts": reload.conflicts,
    }


_WIDGET_VIEW = "application/vnd.jupyter.widget-view+json"


def _source_of_outputs(cell: Cell) -> str:
    """The code that made the cell's outputs: they are shown again only next to that code."""
    if cell.outputs_are_old and cell.old_outputs_source is not None:
        return cell.old_outputs_source
    # As the file keeps it, which is what the cell's source is when the lab opens again.
    return stored_source("code", cell.executed_source or cell.source)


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
