"""Merging a lab file that another program changed into the notebook on screen.

Three versions of the lab meet here:

- the base: the file as Workspace last read or wrote it;
- the file as it is now, changed by an editor, an agent or git;
- the cells on screen: the base plus whatever was typed here and not saved yet.

Each cell is decided on its own. A cell only the file changed takes the
file's version; a cell only typed in here keeps the typing; a cell changed in
both takes the file's version and keeps the typing aside to restore. Added,
removed and moved cells follow the file. Every cell the file changed is put
under review (see `Cell.review_by`), so the participant sees what changed and
can revert it; nothing changes invisibly.

Cells are matched between versions by their content and order (difflib), not
by position: a cell inserted at the top must not make every cell below look
changed.
"""

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..labfile import LabCell, stored_source
from .document import Cell

# What identifies a cell's content: everything the lab file holds about it.
Key = tuple[str, str, str, str]


@dataclass
class Reload:
    """The cells after merging, and what the file changed, for the notice."""

    cells: list[Cell]
    changed: list[str] = field(default_factory=list)  # ids of cells whose content the file changed
    added: list[str] = field(default_factory=list)  # ids of cells the file added
    removed: int = 0  # cells the file removed
    conflicts: list[str] = field(default_factory=list)  # ids changed both here and in the file

    @property
    def anything(self) -> bool:
        return bool(self.changed or self.added or self.removed)


def merge(
    base: Sequence[LabCell],
    file: Sequence[LabCell],
    current: Sequence[Cell],
    new_cell: Callable[[LabCell], Cell],
) -> Reload:
    """Merge the file's cells into the current ones; `new_cell` makes a cell, with a new id, for an added one.

    Cells on screen are reused, not copied, so their outputs and run state stay.
    """
    file_of_base = _align([_lab_key(c) for c in base], [_lab_key(c) for c in file])
    current_of_base = _align([_lab_key(c) for c in base], [_cell_key(c) for c in current])
    base_of_file = {position: (b, same) for b, (position, same) in file_of_base.items()}
    reload = Reload(cells=[])

    for position, file_cell in enumerate(file):
        if position not in base_of_file:
            reload.cells.append(_added(new_cell(file_cell), reload))
            continue
        b, file_same = base_of_file[position]
        if b not in current_of_base:
            # Deleted here and not saved yet: the deletion stands unless the file changed the cell.
            if not file_same:
                reload.cells.append(_added(new_cell(file_cell), reload))
            continue
        c, here_same = current_of_base[b]
        cell = current[c]
        if not file_same:
            _take_from_file(cell, file_cell, conflict=not here_same)
            reload.changed.append(cell.id)
            if not here_same:
                reload.conflicts.append(cell.id)
        reload.cells.append(cell)

    # Cells the file removed: on screen and in the base, but no longer in the file.
    reload.removed = sum(1 for b in current_of_base if b not in file_of_base)
    from_base = {c for c, _ in current_of_base.values()}
    _keep_cells_added_here(current, from_base, reload.cells)
    return reload


def _keep_cells_added_here(current: Sequence[Cell], from_base: set[int], cells: list[Cell]) -> None:
    """Put cells inserted here (and not saved yet) back, each after the cell it followed."""
    for position, cell in enumerate(current):
        if position in from_base:
            continue
        before = next((current[p] for p in range(position - 1, -1, -1) if current[p] in cells), None)
        cells.insert(cells.index(before) + 1 if before is not None else 0, cell)


def _take_from_file(cell: Cell, file_cell: LabCell, conflict: bool) -> None:
    """Give a cell the file's content and put the change under review."""
    if conflict:
        # Restoring brings back what was typed here; the file's version is what shows.
        cell.review_baseline, cell.review_by = cell.source, "outside_conflict"
    else:
        cell.start_review("outside")
    cell.cell_type, cell.source = file_cell.cell_type, file_cell.source
    cell.options, cell.title = dict(file_cell.options), file_cell.title
    if cell.review_baseline == cell.source and not cell.review_added:
        cell.end_review()  # back where it was: nothing to review


def _added(cell: Cell, reload: Reload) -> Cell:
    cell.review_baseline, cell.review_added, cell.review_by = "", True, "outside"
    reload.added.append(cell.id)
    return cell


def same_cells(file: Sequence[LabCell], current: Sequence[Cell]) -> bool:
    """Whether the file holds exactly the cells on screen (it may still differ in its header or layout)."""
    return [_lab_key(c) for c in file] == [_cell_key(c) for c in current]


def _align(a: Sequence[Key], b: Sequence[Key]) -> dict[int, tuple[int, bool]]:
    """Which cell of `b` each cell of `a` became, and whether it is unchanged.

    Unchanged cells are matched first, in order. A cell that moved shows up as
    removed in one place and added in another: such a pair with the same
    content is matched next. A run of cells replaced by a run of others is
    paired up in order (a changed cell); what is left over was added or removed.
    """
    pairs: dict[int, tuple[int, bool]] = {}
    replaced: list[tuple[int, int, int, int]] = []
    for tag, a1, a2, b1, b2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            pairs.update({a1 + k: (b1 + k, True) for k in range(a2 - a1)})
        else:
            replaced.append((a1, a2, b1, b2))

    # Moves: the same content left one place and arrived at another.
    unmatched_b = [j for _, _, b1, b2 in replaced for j in range(b1, b2)]
    for a1, a2, _, _ in replaced:
        for i in range(a1, a2):
            j = next((j for j in unmatched_b if b[j] == a[i]), None)
            if j is not None:
                pairs[i] = (j, True)
                unmatched_b.remove(j)

    # Changes: what remains of a replaced run, paired in order.
    for a1, a2, b1, b2 in replaced:
        left_a = [i for i in range(a1, a2) if i not in pairs]
        left_b = [j for j in range(b1, b2) if j in unmatched_b]
        pairs.update({i: (j, False) for i, j in zip(left_a, left_b, strict=False)})
    return pairs


def _lab_key(cell: LabCell) -> Key:
    return (cell.cell_type, cell.source, json.dumps(cell.options, sort_keys=True), cell.title)


def _cell_key(cell: Cell) -> Key:
    # As the file would hold it: a cell typed with a final newline still matches the file.
    source = stored_source(cell.cell_type, cell.source)
    return (cell.cell_type, source, json.dumps(cell.options, sort_keys=True), cell.title)
