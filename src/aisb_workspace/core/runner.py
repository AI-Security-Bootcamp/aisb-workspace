"""Running cells: whose turn it is, what the kernel is doing, and where output goes.

The kernel runs one piece of code at a time. `CellRunner` decides the order:
a requested run is "queued" until its turn, then "running" until the kernel
has finished it. A run that has started is always followed to its real end,
even if whoever asked for it has stopped waiting, so a cell never shows
"finished" while its code is still executing.

A run belongs to its cell: when the cell is removed (deleted, reverted, undone, or
gone from the lab file), a queued run is dropped at its turn and a running one is
interrupted, so no code runs that is no longer on screen.
"""

import asyncio
import logging
import time
from collections.abc import Callable, Sequence
from typing import Any, Literal

from . import outputs
from .debounce import Throttled
from .document import Actor, Cell, Notebook
from .kernel import Kernel, Message
from .widgets import WidgetRelay

log = logging.getLogger(__name__)

Event = dict[str, Any]
Broadcast = Callable[[Event], None]
# How a requested run ended: it ran without error, it raised, it was still running
# when its time limit passed, or it never got its turn (interrupted, or no kernel).
RunResult = Literal["ok", "failed", "timed_out", "cancelled"]

# After a time limit interrupts a run, how long to wait for the kernel to wind it up.
INTERRUPT_GRACE = 10.0


class KernelState:
    """The kernel's state as participants see it, and a way to wait until it can run code."""

    def __init__(self, broadcast: Broadcast):
        self.status = "starting"  # starting, idle, busy, restarting or failed
        self.message = ""
        self._broadcast = broadcast
        self._settled = asyncio.Event()  # set while the kernel is neither starting nor restarting

    def set(self, status: str, message: str = "") -> None:
        self.status, self.message = status, message
        if status in ("starting", "restarting"):
            self._settled.clear()
        else:
            self._settled.set()
        self._broadcast({"type": "kernel", "status": status, "message": message})

    async def usable(self) -> bool:
        """Wait out a start or restart; False if there is no kernel to run code on."""
        await self._settled.wait()
        return self.status != "failed"


class CellRunner:
    def __init__(
        self,
        notebook: Notebook,
        kernel: Kernel,
        widgets: WidgetRelay,
        state: KernelState,
        broadcast: Broadcast,
        on_finished: Callable[[], None],
        is_as_handed_out: Callable[[Cell], bool],
        output_delay: float,
    ):
        self._notebook = notebook
        self._kernel = kernel
        self._widgets = widgets
        self._state = state
        self._broadcast = broadcast
        self._on_finished = on_finished
        self._is_as_handed_out = is_as_handed_out
        self._turn = asyncio.Lock()
        # Raised by an interrupt or a restart; a run queued before that is dropped at its turn.
        self._interrupts = 0
        self._started = 0  # runs started in the current kernel
        # The cell whose code the kernel is running, even if it has since been removed.
        self.running: Cell | None = None
        self._stopping: asyncio.Future[None] | None = None  # interrupting a removed running cell
        # The `input()` call that is waiting for the participant, as the event that announced it.
        self.input_request: Event | None = None
        self._pending_output: dict[str, list[outputs.Change]] = {}
        self._output_soon = Throttled(output_delay, self.flush_output)

    # ---- requesting runs ----

    async def run(self, cell: Cell, actor: Actor, time_limit: float | None = None) -> RunResult:
        """Run one cell when it is its turn.

        `time_limit` counts from the moment the cell starts running, not while
        it waits behind other runs. When it passes, the cell is interrupted.
        """
        if cell.cell_type != "code":
            return "ok"
        self._mark_queued(cell)
        return await self._follow(cell, actor, time_limit, self._interrupts)

    async def run_in_order(self, cells: Sequence[Cell], actor: Actor) -> bool:
        """Run code cells one after another, stopping at the first that does not succeed."""
        cells = [cell for cell in cells if cell.cell_type == "code"]
        # Stop drops all of them: also those after a cell that caught the interrupt and succeeded.
        requested_at = self._interrupts
        for cell in cells:
            self._mark_queued(cell)
        try:
            for cell in cells:
                result = await self._follow(cell, actor, None, requested_at)
                # A cell removed meanwhile is skipped; the cells still there go on running.
                if result != "ok" and self._present(cell):
                    return False
            return True
        finally:
            for cell in cells:
                self._unmark_queued(cell)  # whatever did not get its turn

    async def interrupt(self, only: Actor | None = None) -> None:
        """Stop the running cell and drop the runs waiting behind it.

        With `only`, act only if the running cell was started by that actor, and
        leave other runs alone: the assistant must not stop the participant's work.
        """
        if only is not None:
            if self.running is not None and self.running.run_by == only:
                await self._kernel.interrupt()
            return
        self._interrupts += 1
        await self._kernel.interrupt()

    def cells_changed(self) -> None:
        """The notebook's cells changed: interrupt the running cell if it is no longer there.

        Queued runs of removed cells need nothing here: each is dropped when its turn comes.
        """
        running = self.running
        if running is None or self._present(running) or self._stopping is not None:
            return
        self._stopping = asyncio.ensure_future(self._kernel.interrupt())
        self._stopping.add_done_callback(lambda _: setattr(self, "_stopping", None))

    def answer_input(self, value: str) -> None:
        """Pass what the participant typed to the `input()` call that is waiting."""
        if self.input_request is not None:
            self._broadcast({"type": "input_answered", "id": self.input_request["id"]})
            self.input_request = None
            self._kernel.send_input(value)

    def forget(self) -> None:
        """The kernel is being replaced: drop queued runs and everything about the old one."""
        self._interrupts += 1
        self._started = 0
        self.input_request = None
        self._pending_output.clear()

    # ---- one run, from request to end ----

    async def _follow(
        self, cell: Cell, actor: Actor, time_limit: float | None, requested_at: int
    ) -> RunResult:
        """Start a run and wait for it, without tying its fate to whoever is waiting.

        `requested_at` counts the interrupts before the run was asked for: one since then drops it.
        """
        started = asyncio.Event()
        run = asyncio.ensure_future(self._run(cell, actor, requested_at, started))
        try:
            if time_limit is None:
                return await asyncio.shield(run)
            await _first_of(run, started)
            if await _finishes_within(run, time_limit):
                return run.result()
            await self._kernel.interrupt()
            await _finishes_within(run, INTERRUPT_GRACE)
            return "timed_out"
        except asyncio.CancelledError:
            # The caller gave up (the assistant's turn was stopped, say). A run that has not
            # started is dropped; one that has is followed to its end in the background.
            if not started.is_set():
                run.cancel()
            raise

    async def _run(self, cell: Cell, actor: Actor, requested_at: int, started: asyncio.Event) -> RunResult:
        try:
            async with self._turn:
                if requested_at != self._interrupts or not await self._state.usable():
                    return self._drop(cell)
                if requested_at != self._interrupts:  # restarted while this run waited for the kernel
                    return self._drop(cell)
                if not self._present(cell):  # removed while it waited its turn
                    return self._drop(cell)
                started.set()
                return await self._execute(cell, actor)
        except asyncio.CancelledError:
            self._drop(cell)
            raise

    async def _execute(self, cell: Cell, actor: Actor) -> RunResult:
        self._started += 1
        sequence = self._started
        cell.status, cell.run_by, cell.outputs_are_old = "running", actor, False
        cell.outputs = []
        cell.executed_source, cell.run_ok, cell.run_sequence = cell.source, None, sequence
        cell.run_started_at, cell.has_run = time.time(), True
        folder = outputs.Folder(cell.outputs)
        self._pending_output[cell.id] = [{"kind": "clear"}]
        self.flush_output()
        self._broadcast_run(cell)
        self._state.set("busy")

        def on_message(message: Message) -> None:
            if cell.run_sequence != sequence:
                return  # late output of an earlier run of this cell
            kind = message["msg_type"]
            if kind == "execute_input":
                cell.execution_count = message["content"]["execution_count"]
            elif kind == "input_request":
                self._ask_for_input(cell, message["content"])
            elif self._widgets.capture(message):
                pass  # an Output widget shows this, not the cell
            elif kind == "update_display_data":
                # The display being updated may belong to any cell.
                for owner in self._notebook.cells:
                    self._queue_output(owner, outputs.update_display(owner.outputs, message))
            else:
                self._queue_output(cell, folder.apply(message))

        self.running = cell
        try:
            reply = await self._kernel.execute(cell.source, on_message)
        except Exception:
            log.exception("Running %s failed inside Workspace", cell.id)
            reply = {}
        finally:
            self.running = None
        if self.input_request and self.input_request["id"] == cell.id:
            self.input_request = None
        if cell.run_sequence == sequence:  # not if the kernel was restarted under the run
            cell.status, cell.run_ok = "idle", reply.get("status") == "ok"
            if cell.run_ok and not self._is_as_handed_out(cell):
                cell.worked_source = cell.executed_source
            elif not cell.run_ok and cell.worked_source == cell.executed_source:
                cell.worked_source = None
            self.flush_output()
            self._broadcast_run(cell)
        if self._state.status == "busy":  # not if the kernel is restarting or has failed
            self._state.set("idle")
        self._on_finished()
        return "ok" if reply.get("status") == "ok" else "failed"

    def _ask_for_input(self, cell: Cell, content: dict[str, Any]) -> None:
        self.flush_output()  # show what led up to the question before asking it
        self.input_request = {
            "type": "input_request",
            "id": cell.id,
            "prompt": content.get("prompt", ""),
            "password": content.get("password", False),
        }
        self._broadcast(self.input_request)

    def _present(self, cell: Cell) -> bool:
        """Whether this very cell is still in the notebook (an undo may bring back a new one with its id)."""
        return any(other is cell for other in self._notebook.cells)

    def _mark_queued(self, cell: Cell) -> None:
        if cell.status == "idle":  # a cell that is running keeps saying so
            cell.status = "queued"
            self._broadcast_run(cell)

    def _unmark_queued(self, cell: Cell) -> None:
        if cell.status == "queued":
            cell.status = "idle"
            self._broadcast_run(cell)

    def _drop(self, cell: Cell) -> RunResult:
        self._unmark_queued(cell)
        return "cancelled"

    # ---- events ----

    def _broadcast_run(self, cell: Cell) -> None:
        self._broadcast(
            {
                "type": "cell_run",
                "id": cell.id,
                "status": cell.status,
                "execution_count": cell.execution_count,
                "executed_source": cell.executed_source,
                "run_ok": cell.run_ok,
                "run_by": cell.run_by,
                "run_started_at": cell.run_started_at,
                "has_run": cell.has_run,
                "worked_source": cell.worked_source,
            }
        )

    def _queue_output(self, cell: Cell, changes: list[outputs.Change]) -> None:
        """Buffer output changes briefly: a print or display loop becomes a few updates per second."""
        if changes:
            self._pending_output.setdefault(cell.id, []).extend(changes)
            self._output_soon.trigger()

    def flush_output(self) -> None:
        pending, self._pending_output = self._pending_output, {}
        for cell_id, changes in pending.items():
            self._broadcast({"type": "cell_output", "id": cell_id, "changes": _compact(changes)})


async def _first_of(run: "asyncio.Future[RunResult]", started: asyncio.Event) -> None:
    """Wait until the run has started, or has ended without starting."""
    waiting = asyncio.ensure_future(started.wait())
    either: set[asyncio.Future[Any]] = {run, waiting}
    try:
        await asyncio.wait(either, return_when=asyncio.FIRST_COMPLETED)
    finally:
        waiting.cancel()


async def _finishes_within(run: "asyncio.Future[RunResult]", seconds: float) -> bool:
    done, _ = await asyncio.wait({run}, timeout=seconds)
    return bool(done)


def _compact(changes: list[outputs.Change]) -> list[outputs.Change]:
    """The same result in fewer changes: a loop that redraws its output sends only the last drawing.

    What comes before the last clear is wiped by it. After that clear, outputs are only
    appended, so an output's index stays put, and a replace makes earlier changes to the
    same output pointless. Consecutive text for one stream output is joined.
    """
    clears = [i for i, change in enumerate(changes) if change["kind"] == "clear"]
    if clears:
        changes = changes[clears[-1] :]
    replaced_last = {change["index"]: i for i, change in enumerate(changes) if change["kind"] == "replace"}
    changes = [
        change
        for i, change in enumerate(changes)
        if change["kind"] not in ("replace", "append_text") or replaced_last.get(change["index"], i) <= i
    ]
    merged: list[outputs.Change] = []
    for change in changes:
        last = merged[-1] if merged else None
        if last and last["kind"] == change["kind"] == "append_text" and last["index"] == change["index"]:
            merged[-1] = {**last, "text": last["text"] + change["text"]}
        else:
            merged.append(change)
    return merged
