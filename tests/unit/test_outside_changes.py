"""The lab file changed by another program (an editor, an agent, git) while Workspace has it open."""

import pytest

from aisb_workspace.core.document import Cell
from aisb_workspace.core.reload import merge
from aisb_workspace.labfile import LabCell

from .test_session import LAB, Lab


@pytest.fixture
async def lab(tmp_path):
    return await Lab(tmp_path).start()


def edit_file(lab, old: str, new: str) -> None:
    """What another program does: change the lab file on disk."""
    text = lab.path.read_text()
    assert old in text
    lab.path.write_text(text.replace(old, new))


async def test_a_cell_changed_in_the_file_is_taken_in_and_marked_for_review(lab):
    edit_file(lab, "print one", "print('from the editor')")

    lab.session.check_lab_file()

    cell = lab.cell("c04")
    assert cell.source == "print('from the editor')"
    assert (cell.review_baseline, cell.review_by) == ("print one", "outside")
    assert lab.of_type("lab_reloaded") == [
        {"type": "lab_reloaded", "changed": ["c04"], "added": [], "removed": 0, "conflicts": []}
    ]


async def test_the_file_is_not_rewritten_after_taking_it_in(lab):
    # Another editor's formatting (here: extra blank lines) is left as it wrote it.
    text = LAB.replace("print one", "print('edited')").replace("# %%\nprint", "\n\n# %%\nprint")
    lab.path.write_text(text)

    lab.session.check_lab_file()
    await lab.session.settle()

    assert lab.path.read_text() == text
    assert lab.of_type("saved")  # browsers are told the file holds what they show


async def test_a_cell_saved_with_a_final_newline_takes_an_outside_change_without_a_conflict(lab):
    lab.session.set_source("c04", "print two\n", "participant")  # the file keeps "print two"
    await lab.session.settle()
    edit_file(lab, "print two", "print three")

    lab.session.check_lab_file()

    cell = lab.cell("c04")
    assert cell.source == "print three"
    assert cell.review_by == "outside", "nothing was unsaved here, so it is no conflict"


async def test_typing_here_that_is_not_saved_yet_is_kept_and_saved(lab):
    lab.session.set_source("c04", "print two", "participant")  # not saved yet
    edit_file(lab, "LIMIT = 5", "LIMIT = 7")

    lab.session.check_lab_file()
    await lab.session.settle()

    assert lab.cell("c02").source.startswith("LIMIT = 7")
    assert lab.cell("c04").source == "print two" and lab.cell("c04").review_baseline is None
    assert "LIMIT = 7" in lab.path.read_text() and "print two" in lab.path.read_text()


async def test_a_cell_changed_in_both_shows_the_file_and_keeps_the_typing_to_restore(lab):
    lab.session.set_source("c04", "print two", "participant")
    edit_file(lab, "print one", "print three")

    lab.session.check_lab_file()

    cell = lab.cell("c04")
    assert cell.source == "print three"
    assert (cell.review_baseline, cell.review_by) == ("print two", "outside_conflict")
    assert lab.of_type("lab_reloaded")[0]["conflicts"] == ["c04"]

    lab.session.resolve_review("c04", keep=False)  # "Restore mine"
    await lab.session.settle()
    assert lab.cell("c04").source == "print two" and "print two" in lab.path.read_text()


async def test_added_cells_leave_the_others_and_their_outputs_alone(lab):
    lab.cell("c04").outputs = [{"output_type": "stream", "name": "stdout", "text": "one\n"}]
    lab.path.write_text("# %%\nimport os\n\n" + LAB)

    lab.session.check_lab_file()

    ids = [cell.id for cell in lab.session.notebook.cells]
    assert ids == ["c06", "c01", "c02", "c03", "c04", "c05"]
    assert lab.cell("c06").review_added and lab.cell("c06").review_by == "outside"
    assert lab.cell("c04").outputs and lab.cell("c04").review_baseline is None
    assert lab.of_type("lab_reloaded")[0]["added"] == ["c06"]


async def test_reverting_an_added_cell_removes_it(lab):
    lab.path.write_text(LAB + "\n# %%\nprint('new')\n")
    lab.session.check_lab_file()

    lab.session.resolve_review("c06", keep=False)

    assert "c06" not in [cell.id for cell in lab.session.notebook.cells]


async def test_a_removal_is_undone_with_undo_and_written_back(lab):
    edit_file(lab, "# %%\nprint one\n\n", "")

    lab.session.check_lab_file()
    assert lab.of_type("lab_reloaded")[0]["removed"] == 1
    assert "c04" not in [cell.id for cell in lab.session.notebook.cells]

    lab.session.undo()
    await lab.session.settle()
    assert lab.cell("c04").source == "print one" and "print one" in lab.path.read_text()


async def test_a_file_that_is_not_a_lab_pauses_saving_until_it_is_one_again(lab):
    valid = lab.path.read_text()
    lab.path.write_text("# ---\n# aisb:\n#   bogus: 1\n# ---\n" + valid)

    lab.session.check_lab_file()
    assert "not a valid lab" in lab.of_type("save_failed")[0]["message"]
    lab.session.set_source("c04", "print two", "participant")
    await lab.session.settle()
    assert "bogus" in lab.path.read_text()  # not overwritten while broken

    lab.path.write_text(valid.replace("LIMIT = 5", "LIMIT = 6"))
    lab.session.check_lab_file()
    await lab.session.settle()
    assert lab.session.snapshot()["save_problem"] == ""
    assert "LIMIT = 6" in lab.path.read_text() and "print two" in lab.path.read_text()


async def test_a_file_that_is_gone_pauses_saving_until_it_is_back(lab):
    text = lab.path.read_text()
    lab.path.unlink()

    lab.session.check_lab_file()
    assert "is gone" in lab.of_type("save_failed")[0]["message"]
    lab.session.set_source("c04", "print two", "participant")
    await lab.session.settle()
    assert not lab.path.exists()

    lab.path.write_text(text)  # back, as git checkout brings it
    lab.session.check_lab_file()
    await lab.session.settle()
    assert "print two" in lab.path.read_text()


async def test_a_save_that_finds_the_file_changed_takes_it_in_first(lab):
    edit_file(lab, "LIMIT = 5", "LIMIT = 8")  # the watcher has not noticed yet

    lab.session.set_source("c04", "print two", "participant")
    await lab.session.settle()
    await lab.session.settle()

    text = lab.path.read_text()
    assert "LIMIT = 8" in text and "print two" in text
    assert lab.cell("c02").review_by == "outside"


async def test_a_new_title_in_the_file_applies_at_once(lab):
    lab.path.write_text('# ---\n# aisb:\n#   title: "Renamed"\n# ---\n' + LAB)

    lab.session.check_lab_file()

    assert lab.session.snapshot()["title"] == "Renamed"
    assert not lab.of_type("lab_reloaded")  # no cell changed
    assert not lab.session.snapshot()["can_undo"]  # and nothing to undo


async def test_an_unchanged_file_is_left_alone(lab):
    lab.path.write_text(lab.path.read_text())

    lab.session.check_lab_file()

    assert not lab.of_type("lab_reloaded") and not lab.of_type("notebook")


# ---- matching cells between versions ----


def cells(*sources: str) -> list[LabCell]:
    return [LabCell("code", source, {}, "") for source in sources]


def on_screen(*sources: str) -> list[Cell]:
    return [Cell(id=f"s{number}", cell_type="code", source=source) for number, source in enumerate(sources)]


def new_cell(lab_cell: LabCell) -> Cell:
    return Cell(id=f"new:{lab_cell.source}", cell_type=lab_cell.cell_type, source=lab_cell.source)


def test_a_moved_cell_is_matched_by_its_content():
    current = on_screen("a", "b", "c")

    reload = merge(cells("a", "b", "c"), cells("c", "a", "b"), current, new_cell)

    assert [cell.id for cell in reload.cells] == ["s2", "s0", "s1"]


def test_a_cell_changed_next_to_an_insertion_is_paired_with_its_old_self():
    current = on_screen("a", "b", "c")

    reload = merge(cells("a", "b", "c"), cells("a", "x", "B", "c"), current, new_cell)

    assert [cell.id for cell in reload.cells] == ["s0", "s1", "new:B", "s2"]
    assert reload.cells[1].source == "x" and reload.changed == ["s1"] and reload.added == ["new:B"]


def test_a_cell_added_here_and_not_saved_stays_where_it_was():
    current = on_screen("a", "mine", "b")

    reload = merge(cells("a", "b"), cells("a", "b", "c"), current, new_cell)

    assert [cell.source for cell in reload.cells] == ["a", "mine", "b", "c"]


async def test_typing_done_while_saving_is_paused_is_kept_when_the_lab_closes(lab):
    lab.path.unlink()  # git checkout to a branch without the lab
    lab.session.check_lab_file()
    lab.session.set_source("c04", "print typed_while_paused", "participant")

    await lab.session.close()

    kept = list((lab.path.parent / ".aisb-workspace").glob("day1_workspace.py.unsaved-*.py"))
    assert len(kept) == 1 and "typed_while_paused" in kept[0].read_text()


async def test_a_write_landing_while_a_change_is_taken_in_is_not_overwritten(lab):
    """The stamp is taken before reading: a second write after the read still counts as a change."""
    edit_file(lab, "print one", "print('first editor')")
    text = lab.session.files.peek_lab()
    lab.path.write_text(text.replace("first editor", "a formatter, a moment later"))  # after the read
    lab.session.files.adopt(text)

    from aisb_workspace.core.files import LabChangedOutside

    with pytest.raises(LabChangedOutside):
        lab.session.files.write_lab(text)
    assert "a formatter, a moment later" in lab.path.read_text()
