import pytest

from aisb_workspace.core.document import Notebook, UnknownCell
from aisb_workspace.labfile import parse_lab, serialize_lab

LAB = """\
# %% [markdown]
# Instructions

# %% Settings hide_code=true
LIMIT = 5  # @param


# %% exercise="double"
def double(x):
    pass
"""


def notebook():
    return Notebook.from_lab(parse_lab(LAB))


def test_cells_get_ids_in_order_and_keep_file_content():
    book = notebook()

    assert [cell.id for cell in book.cells] == ["c01", "c02", "c03"]
    assert book.get("c02").title == "Settings"
    assert book.get("c03").exercise == "double"
    assert serialize_lab(book.to_lab()) == LAB


def test_insert_places_the_cell_and_never_reuses_an_id():
    book = notebook()

    top = book.insert("first", "code", after="")
    middle = book.insert("after settings", "code", after="c02")
    book.remove(middle.id)
    end = book.insert("last", "markdown", after=None)

    assert [cell.id for cell in book.cells] == [top.id, "c01", "c02", "c03", end.id]
    assert len({top.id, middle.id, end.id}) == 3


def test_move_stays_within_the_notebook():
    book = notebook()

    book.move("c03", -5)
    assert [cell.id for cell in book.cells] == ["c03", "c01", "c02"]
    book.move("c03", 1)
    assert [cell.id for cell in book.cells] == ["c01", "c03", "c02"]


def test_unknown_cell_is_reported():
    with pytest.raises(UnknownCell):
        notebook().get("c99")


def test_cell_json_describes_forms():
    cells = {cell["id"]: cell for cell in (c.to_json() for c in notebook().cells)}

    assert cells["c02"]["form"]["fields"][0]["name"] == "LIMIT"
    assert cells["c03"]["form"] is None


def test_up_to_date_means_ran_ok_and_not_edited_since():
    cell = notebook().get("c03")
    assert not cell.is_up_to_date

    cell.executed_source, cell.run_ok = cell.source, True
    assert cell.is_up_to_date

    cell.source += "\n# edited"
    assert not cell.is_up_to_date


def test_a_form_whose_code_does_not_parse_is_reported_as_broken_not_as_gone():
    from aisb_workspace.core.document import Cell

    broken = Cell(id="c01", cell_type="code", source="LIMIT = (5  # @param").to_json()
    plain = Cell(id="c02", cell_type="code", source="LIMIT = 5").to_json()

    assert (broken["form"], broken["form_broken"]) == (None, True)
    assert (plain["form"], plain["form_broken"]) == (None, False)
