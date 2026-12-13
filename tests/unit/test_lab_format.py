import pytest

from aisb_workspace.labfile import LabFileError, parse_lab, serialize_lab

LAB = """\
# ---
# aisb:
#   title: Demo lab
#   solutions: demo_solution.py
#   files: [utils.py]
# ---

# %% [markdown]
# # Heading
#
# Prose with a # hash.


# %% exercise="double" prompts=["What else could I try?"] solution=false
def double(x):
    return x * 2  # %% not a marker


# %% Scratch pad
print(double(2))
"""


def test_parse_reads_header_cells_and_options():
    lab = parse_lab(LAB)

    assert lab.settings.title == "Demo lab"
    assert lab.settings.solutions == "demo_solution.py"
    assert lab.settings.files == ["utils.py"]
    assert [cell.cell_type for cell in lab.cells] == ["markdown", "code", "code"]
    assert lab.cells[0].source == "# Heading\n\nProse with a # hash."
    assert lab.cells[1].options == {
        "exercise": "double",
        "prompts": ["What else could I try?"],
        "solution": False,
    }
    assert lab.cells[1].source.endswith("# %% not a marker")
    assert lab.cells[2].title == "Scratch pad"


def test_serialize_round_trips_a_formatted_file():
    """Blank lines follow code formatters: two around a function, one elsewhere."""
    assert serialize_lab(parse_lab(LAB)) == LAB


def test_code_before_the_first_marker_is_a_cell():
    lab = parse_lab("import os\n\n# %%\nprint(os.name)\n")

    assert [cell.source for cell in lab.cells] == ["import os", "print(os.name)"]


def test_file_without_header_has_default_settings():
    lab = parse_lab("# %%\nx = 1\n")

    assert lab.settings.title is None
    assert lab.settings.files == []


@pytest.mark.parametrize(
    "text",
    [
        "# ---\n# aisb:\n#   title: never closed\n\n# %%\nx = 1\n",
        "# ---\n# aisb:\n#   colour: blue\n# ---\n",
        "# ---\n# aisb: [unbalanced\n# ---\n",
    ],
    ids=["unclosed header", "unknown setting", "invalid yaml"],
)
def test_broken_header_is_reported(text):
    with pytest.raises(LabFileError):
        parse_lab(text)


def test_an_empty_answer_cell_is_just_its_marker_line():
    text = '# %% [markdown] editable=true placeholder="Your notes"\n\n# %%\nx = 1\n'

    lab = parse_lab(text)

    assert (lab.cells[0].source, lab.cells[0].options["placeholder"]) == ("", "Your notes")
    assert serialize_lab(lab) == text
