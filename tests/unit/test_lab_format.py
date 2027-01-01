import pytest

from aisb_workspace.labfile import LabCell, LabFile, LabFileError, parse_lab, serialize_lab, stored_source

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


def test_only_a_marker_followed_by_a_space_or_nothing_starts_a_cell():
    lab = parse_lab("# %%\n# %%timeit is a comment here\nx = 1\n")

    assert [cell.source for cell in lab.cells] == ["# %%timeit is a comment here\nx = 1"]


def test_code_typed_under_instructions_without_a_marker_stays_code():
    # As typed in another editor: code below a Markdown cell, with no `# %%` line of its own.
    lab = parse_lab("# %% [markdown]\n# Hi\n\nx = 1\nprint(x)\n")

    assert [(cell.cell_type, cell.source) for cell in lab.cells] == [
        ("markdown", "Hi"),
        ("code", "x = 1\nprint(x)"),
    ]
    assert serialize_lab(lab) == "# %% [markdown]\n# Hi\n\n# %%\nx = 1\nprint(x)\n", (
        "not turned into comments"
    )


@pytest.mark.parametrize(
    ("marker", "cell_type", "title", "options"),
    [
        ("# %% Train with lr=0.01 and more", "code", "Train with lr=0.01 and more", {}),
        ('# %% exercise="a" my notes', "code", 'exercise="a" my notes', {}),
        ("# %% check a==b", "code", "check a==b", {}),
        ("# %% Parse the [md] tag", "code", "Parse the [md] tag", {}),  # not the tag in mid-title
        ("# %% Notes [markdown] editable=true", "markdown", "Notes", {"editable": True}),
        (
            '# %% Setup hide_code=true prompts=["Why, and how?"]',
            "code",
            "Setup",
            {"hide_code": True, "prompts": ["Why, and how?"]},
        ),
    ],
)
def test_free_text_on_a_marker_line_is_kept_as_written(marker, cell_type, title, options):
    text = f"{marker}\n# body\n"
    [cell] = parse_lab(text).cells

    assert (cell.cell_type, cell.title, cell.options) == (cell_type, title, options)
    assert serialize_lab(parse_lab(text)).split("\n")[0] == marker


@pytest.mark.parametrize(
    "markdown",
    ["```\n%%timeit\nx\n```", "%% Notes", "%%", "\\%% with a backslash typed"],
    ids=["a cell magic in a code example", "a line that reads as a marker", "a bare marker", "a backslash"],
)
def test_markdown_lines_starting_with_percent_signs_read_back_as_typed(markdown):
    saved = serialize_lab(LabFile(cells=[LabCell("markdown", markdown)]))

    assert parse_lab(saved).cells == [LabCell("markdown", markdown)]
    assert serialize_lab(parse_lab(saved)) == saved


def test_a_cell_magic_in_markdown_is_saved_as_written():
    text = "# %% [markdown]\n# ```\n# %%timeit\n# x\n# ```\n"
    assert serialize_lab(parse_lab(text)) == text, "no backslash the participant did not type"


def test_brackets_inside_an_option_are_not_the_markdown_tag():
    lab = parse_lab('# %% exercise="a" prompts=["What does [markdown] mean?"]\nx = 1\n')

    assert lab.cells[0].cell_type == "code"
    assert lab.cells[0].options["prompts"] == ["What does [markdown] mean?"]


def test_text_starting_with_two_percent_signs_does_not_become_a_marker():
    from aisb_workspace.labfile import LabCell, LabFile

    text = serialize_lab(LabFile([LabCell("markdown", "%% of samples flagged"), LabCell("code", "x = 1")]))

    assert [cell.cell_type for cell in parse_lab(text).cells] == ["markdown", "code"]


@pytest.mark.parametrize(
    "header",
    ["# aisb: [1]", "# aisb:\n#   files: utils.py", "# aisb:\n#   title: [not, text]"],
    ids=["section is a list", "files is not a list", "title is not text"],
)
def test_header_values_of_the_wrong_kind_are_reported(header):
    with pytest.raises(LabFileError):
        parse_lab(f"# ---\n{header}\n# ---\n\n# %%\nx = 1\n")


@pytest.mark.parametrize(
    "line", ["# %%", "# %% [markdown]", '# %% exercise="double"', "# \\%%", "# \\\\%% x"]
)
def test_a_marker_line_typed_into_a_code_cell_keeps_the_cell_whole(line):
    """Pasted from VS Code, say: stored escaped, read back exactly as typed."""
    lab = parse_lab('# %% exercise="double"\ndef double(x):\n    pass\n')
    lab.cells[0].source = f"{line}\ndef double(x):\n    return x * 2"

    text = serialize_lab(lab)
    again = parse_lab(text)

    assert len(again.cells) == 1 and again.cells[0].options == {"exercise": "double"}
    assert again.cells[0].source == f"{line}\ndef double(x):\n    return x * 2"
    assert serialize_lab(again) == text


@pytest.mark.parametrize(
    ("cell_type", "source", "stored"),
    [
        ("code", "print(1)\n\n", "print(1)"),
        ("code", "\nprint(1)", "print(1)"),
        ("markdown", "Two spaces for a break  \nnext", "Two spaces for a break\nnext"),
        ("code", "# %% not a marker", "# %% not a marker"),
    ],
)
def test_stored_source_is_what_the_file_reads_back(cell_type, source, stored):
    assert stored_source(cell_type, source) == stored
