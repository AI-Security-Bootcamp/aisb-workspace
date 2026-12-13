import pytest

from aisb_workspace.labfile import FormError, parse_form, set_field_value

CELL = '''\
# @title Tune the monitor
# @markdown Pick a threshold, then run.
threshold = 0.5  # @param {type: "slider", min: 0, max: 1, step: 0.05}
model = "small"  # @param ["small", "large"]
samples = 10  # @param {type: "integer"}
verbose = False  # @param {type: "boolean"}
prompt = """You are a monitor.
Score from 0 to 10."""  # @param {type: "text"}
note = "# @param in a string is not a field"
result = evaluate(prompt, threshold)
'''


def fields(source):
    form = parse_form(source)
    assert form is not None
    return {field.name: field for field in form.fields}


def test_parse_finds_fields_title_and_description():
    form = parse_form(CELL)

    assert form is not None
    assert form.title == "Tune the monitor"
    assert form.description == "Pick a threshold, then run."
    assert [(f.name, f.type, f.value) for f in form.fields] == [
        ("threshold", "slider", 0.5),
        ("model", "dropdown", "small"),
        ("samples", "integer", 10),
        ("verbose", "boolean", False),
        ("prompt", "text", "You are a monitor.\nScore from 0 to 10."),
    ]
    assert fields(CELL)["threshold"].max == 1
    assert fields(CELL)["model"].options == ["small", "large"]


@pytest.mark.parametrize(
    "source",
    ["x = 1\nprint(x)", "x = compute()  # @param", "x = (1  # @param\n", "print('# @param')"],
    ids=["no annotation", "not a literal", "syntax error", "annotation inside a string"],
)
def test_cells_without_valid_fields_are_not_forms(source):
    assert parse_form(source) is None


def test_type_is_inferred_when_not_declared():
    inferred = fields("a = 'x'  # @param\nb = 2  # @param\nc = 1.5  # @param\nd = True  # @param")

    assert {name: f.type for name, f in inferred.items()} == {
        "a": "string",
        "b": "integer",
        "c": "number",
        "d": "boolean",
    }


def test_magics_do_not_stop_a_cell_from_being_a_form():
    assert parse_form("%matplotlib inline\nx = 1  # @param") is not None


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("threshold", 0.75),
        ("model", "large"),
        ("samples", 25),
        ("verbose", True),
        ("prompt", 'Line with "quotes" and a \\ backslash.\nSecond line ends in a quote"'),
        ("prompt", 'Tricky """ triple quotes'),
        ("prompt", "now a single line"),
    ],
)
def test_set_field_value_changes_only_that_field(name, value):
    updated = set_field_value(CELL, name, value)

    after = fields(updated)
    assert after[name].value == value
    before = fields(CELL)
    assert {n: f.value for n, f in after.items() if n != name} == {
        n: f.value for n, f in before.items() if n != name
    }
    assert updated.endswith("result = evaluate(prompt, threshold)\n")


def test_whole_number_from_a_form_stays_an_int_for_integer_fields():
    assert "samples = 3  #" in set_field_value(CELL, "samples", 3.0)


@pytest.mark.parametrize(
    ("name", "value"),
    [("model", "huge"), ("samples", 1.5), ("verbose", "yes"), ("threshold", "high"), ("missing", 1)],
)
def test_invalid_values_are_rejected(name, value):
    with pytest.raises(FormError):
        set_field_value(CELL, name, value)


def test_dropdown_that_allows_input_accepts_other_text():
    source = 'model = "small"  # @param ["small", "large"] {allow-input: true}'

    assert fields(set_field_value(source, "model", "custom"))["model"].value == "custom"


def test_fields_can_have_a_label_and_help_text():
    source = 'LIMIT = 50  # @param {type: "integer", label: "Samples per mode", help: "More is slower."}'

    field = fields(source)["LIMIT"]

    assert (field.label, field.help) == ("Samples per mode", "More is slower.")
    assert parse_form(source).to_json()["fields"][0]["label"] == "Samples per mode"


def test_text_with_a_line_that_looks_like_a_cell_marker_does_not_split_the_cell():
    from aisb_workspace.labfile import LabCell, LabFile, parse_lab, serialize_lab

    value = "Example of notebook code:\n# %% [markdown]\n# %%\nprint(1)"
    source = set_field_value('PROMPT = ""  # @param {type: "text"}', "PROMPT", value)

    reloaded = parse_lab(serialize_lab(LabFile([LabCell("code", source)])))

    assert len(reloaded.cells) == 1
    assert fields(reloaded.cells[0].source)["PROMPT"].value == value
