"""The notebook the participant works on: an ordered list of cells.

This is the in-memory form of a lab file plus what only exists while Workspace
runs: the outputs of each cell, whether it has run, and assistant edits that
are waiting for review. `LabSession` is the only code that changes it.
"""

from dataclasses import dataclass, field
from typing import Any, Literal

from ..labfile import CellType, LabCell, LabFile, LabSettings, is_broken_form, parse_form

Actor = Literal["participant", "assistant"]
RunStatus = Literal["idle", "queued", "running"]


@dataclass
class Cell:
    id: str
    cell_type: CellType
    source: str
    options: dict[str, Any] = field(default_factory=dict)
    title: str = ""
    # Instruction cells that came with the lab cannot be changed outside authoring mode.
    locked: bool = False
    # The source before the assistant's edits that still await review; None when
    # there is nothing to review.
    review_baseline: str | None = None
    # The assistant created this cell and the participant has not kept it yet, so
    # reverting the review removes the cell rather than emptying it.
    added_by_assistant: bool = False

    # ---- run state ----
    status: RunStatus = "idle"
    outputs: list[dict[str, Any]] = field(default_factory=list)
    # The outputs were restored from an earlier run of Workspace: the kernel that made them is gone.
    outputs_are_old: bool = False
    execution_count: int | None = None
    # The source this cell had when it last ran in the current kernel (None: not run).
    executed_source: str | None = None
    # Whether that run finished without an error.
    run_ok: bool | None = None
    # Position of that run among all runs in the current kernel (higher = later).
    run_sequence: int | None = None
    run_by: Actor | None = None
    # When that run started, as seconds since the epoch (the interface shows how long it has been).
    run_started_at: float | None = None

    @property
    def exercise(self) -> str | None:
        """The exercise this cell is the answer to, if any."""
        name = self.options.get("exercise")
        return name if isinstance(name, str) else None

    @property
    def is_up_to_date(self) -> bool:
        """Ran successfully in the current kernel and was not edited since."""
        return self.run_ok is True and self.executed_source == self.source

    def forget_run(self) -> None:
        """Drop everything a run left behind (used when the kernel restarts)."""
        self.status, self.outputs, self.execution_count = "idle", [], None
        self.outputs_are_old = False
        self.executed_source, self.run_ok, self.run_sequence, self.run_by = None, None, None, None
        self.run_started_at = None

    def to_json(self) -> dict[str, Any]:
        form = parse_form(self.source) if self.cell_type == "code" else None
        return {
            "id": self.id,
            "cell_type": self.cell_type,
            "source": self.source,
            "title": self.title,
            "options": self.options,
            "locked": self.locked,
            "review_baseline": self.review_baseline,
            "added_by_assistant": self.added_by_assistant,
            "form": form.to_json() if form else None,
            "form_broken": self.cell_type == "code" and is_broken_form(self.source),
            "status": self.status,
            "outputs": self.outputs,
            "outputs_are_old": self.outputs_are_old,
            "execution_count": self.execution_count,
            "executed_source": self.executed_source,
            "run_ok": self.run_ok,
            "run_by": self.run_by,
            "run_started_at": self.run_started_at,
        }


class UnknownCell(KeyError):
    def __init__(self, cell_id: str):
        super().__init__(cell_id)
        self.cell_id = cell_id

    def __str__(self) -> str:
        return f"No cell with id {self.cell_id!r}."


class Notebook:
    """Cells in order, each with a short id that stays the same while Workspace runs."""

    def __init__(self, cells: list[Cell], settings: LabSettings | None = None, raw_header: str = ""):
        self.cells = cells
        self.settings = settings or LabSettings()
        self._raw_header = raw_header
        self._ids_issued = len(cells)

    @classmethod
    def from_lab(cls, lab: LabFile) -> "Notebook":
        cells = [
            Cell(
                id=f"c{number:02d}",
                cell_type=c.cell_type,
                source=c.source,
                options=dict(c.options),
                title=c.title,
            )
            for number, c in enumerate(lab.cells, start=1)
        ]
        return cls(cells, lab.settings, lab.raw_header)

    def to_lab(self) -> LabFile:
        cells = [LabCell(c.cell_type, c.source, dict(c.options), c.title) for c in self.cells]
        return LabFile(cells=cells, settings=self.settings, raw_header=self._raw_header)

    # ---- lookup ----

    def get(self, cell_id: str) -> Cell:
        for cell in self.cells:
            if cell.id == cell_id:
                return cell
        raise UnknownCell(cell_id)

    def index(self, cell_id: str) -> int:
        return self.cells.index(self.get(cell_id))

    def code_cells(self) -> list[Cell]:
        return [cell for cell in self.cells if cell.cell_type == "code"]

    # ---- structure ----

    def insert(self, source: str, cell_type: CellType, after: str | None) -> Cell:
        """Add a cell after cell `after`; at the top if `after` is "", at the end if None."""
        self._ids_issued += 1
        cell = Cell(id=f"c{self._ids_issued:02d}", cell_type=cell_type, source=source)
        position = len(self.cells) if after is None else 0 if after == "" else self.index(after) + 1
        self.cells.insert(position, cell)
        return cell

    def remove(self, cell_id: str) -> Cell:
        return self.cells.pop(self.index(cell_id))

    def move(self, cell_id: str, offset: int) -> None:
        """Move a cell up (negative offset) or down (positive offset)."""
        old = self.index(cell_id)
        new = max(0, min(len(self.cells) - 1, old + offset))
        self.cells.insert(new, self.cells.pop(old))
