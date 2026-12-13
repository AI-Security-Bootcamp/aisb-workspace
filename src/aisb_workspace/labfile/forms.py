"""Form cells: code cells whose inputs are shown as form fields.

A field is an ordinary assignment of a literal, followed by a `# @param`
comment in the style of Google Colab:

    threshold = 0.5  # @param {type: "slider", min: 0, max: 1, step: 0.05}
    model = "small"  # @param ["small", "large"]
    prompt = \"\"\"You are a monitor...\"\"\"  # @param {type: "text"}

The cell stays valid Python. Editing a field in the UI rewrites the literal in
the cell's source, so the form and the code can never disagree.
"""

import ast
import io
import json
import re
import tokenize
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from .magics import without_magics

FieldType = Literal["string", "text", "number", "integer", "slider", "boolean", "dropdown"]
FieldValue = str | int | float | bool

_PARAM = re.compile(r"#\s*@param\b(?P<spec>.*)$")
_TITLE = re.compile(r"^#\s*@title\b(?P<text>.*)$")
_MARKDOWN = re.compile(r"^#\s*@markdown\b ?(?P<text>.*)$")
# Colab writes specs as JavaScript object literals: {type: "slider", min: 0}.
_BARE_KEY = re.compile(r"([{,]\s*)([A-Za-z_][\w-]*)\s*:")
_STRING = re.compile(r'("(?:[^"\\]|\\.)*")')


@dataclass
class FormField:
    name: str
    type: FieldType
    value: FieldValue
    # What the participant sees instead of the variable name, and a line of help below it.
    label: str = ""
    help: str = ""
    # Choices of a dropdown, and whether other text may be typed in as well.
    options: list[str] = field(default_factory=list)
    allow_input: bool = False
    # Bounds of a slider.
    min: float | None = None
    max: float | None = None
    step: float | None = None
    # Where the literal sits in the cell's source: (line, column) pairs, lines from 1.
    start: tuple[int, int] = (0, 0)
    end: tuple[int, int] = (0, 0)


@dataclass
class Form:
    fields: list[FormField]
    title: str = ""
    description: str = ""

    def to_json(self) -> dict[str, Any]:
        """The form as the UI needs it (source positions are a server-side detail)."""
        fields = [{k: v for k, v in asdict(f).items() if k not in ("start", "end")} for f in self.fields]
        return {"title": self.title, "description": self.description, "fields": fields}


class FormError(ValueError):
    """A form field cannot be set; the message says why."""


def parse_form(source: str) -> Form | None:
    """Find the form fields in a code cell. None if the cell is not a form."""
    if "@param" not in source:
        return None
    try:
        tree = ast.parse(without_magics(source))
    except SyntaxError:
        return None  # while the code is broken, show it as plain code

    lines = source.split("\n")
    comments = _comments_by_line(source)
    fields = []
    for node in tree.body:
        parsed = _field_from_statement(node, comments, lines)
        if parsed:
            fields.append(parsed)
    if not fields:
        return None

    title = next((m.group("text").strip() for line in lines if (m := _TITLE.match(line))), "")
    description = "\n".join(m.group("text") for line in lines if (m := _MARKDOWN.match(line)))
    return Form(fields=fields, title=title, description=description)


def is_broken_form(source: str) -> bool:
    """Whether a cell has form fields that cannot be shown because its code does not parse.

    The interface then keeps showing the form it had, disabled, rather than
    dropping it while the participant is in the middle of fixing a typo.
    """
    if "@param" not in source:
        return False
    try:
        ast.parse(without_magics(source))
    except SyntaxError:
        return True
    return False


def set_field_value(source: str, name: str, value: FieldValue) -> str:
    """Return `source` with the literal of field `name` replaced by `value`."""
    form = parse_form(source)
    target = next((f for f in form.fields if f.name == name), None) if form else None
    if target is None:
        raise FormError(f"This cell has no form field named {name!r}.")
    literal = _python_literal(_coerce(target, value), multiline=target.type == "text")

    lines = source.split("\n")
    (start_line, start_column), (end_line, end_column) = target.start, target.end
    before = lines[start_line - 1][:start_column]
    after = lines[end_line - 1][end_column:]
    return "\n".join([*lines[: start_line - 1], before + literal + after, *lines[end_line:]])


# ---- parsing ------------------------------------------------------------------


def _comments_by_line(source: str) -> dict[int, str]:
    """Map line number -> the comment on that line. Comment-like text inside strings is ignored."""
    comments = {}
    try:
        for token in tokenize.generate_tokens(io.StringIO(without_magics(source)).readline):
            if token.type == tokenize.COMMENT:
                comments[token.start[0]] = token.string
    except (tokenize.TokenError, IndentationError):
        pass
    return comments


def _field_from_statement(node: ast.stmt, comments: dict[int, str], lines: list[str]) -> FormField | None:
    """A field is `name = <literal>  # @param ...` at the top level of the cell."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target, literal = node.targets[0], node.value
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        target, literal = node.target, node.value
    else:
        return None
    if not isinstance(target, ast.Name):
        return None
    assert (
        node.end_lineno is not None and literal.end_lineno is not None and literal.end_col_offset is not None
    )
    param = _PARAM.search(comments.get(node.end_lineno, ""))
    if param is None:
        return None
    try:
        value = ast.literal_eval(literal)
    except (ValueError, TypeError, SyntaxError):
        return None
    if not isinstance(value, str | int | float | bool):
        return None
    spec = _parse_spec(param.group("spec"))
    field_type, options = _field_type(spec, value)
    return FormField(
        name=target.id,
        type=field_type,
        value=value,
        label=str(spec.get("label", "")),
        help=str(spec.get("help", "")),
        options=options,
        allow_input=bool(spec.get("allow-input", False)),
        min=spec.get("min"),
        max=spec.get("max"),
        step=spec.get("step"),
        start=(literal.lineno, _column(lines[literal.lineno - 1], literal.col_offset)),
        end=(literal.end_lineno, _column(lines[literal.end_lineno - 1], literal.end_col_offset)),
    )


def _column(line: str, byte_offset: int) -> int:
    """`ast` counts columns in UTF-8 bytes; strings are indexed in characters."""
    return len(line.encode("utf-8")[:byte_offset].decode("utf-8"))


def _parse_spec(text: str) -> dict[str, Any]:
    """Read what follows `@param`: a list of choices, an object, both, or nothing."""
    remaining = text.strip()
    if '"' not in remaining:
        remaining = remaining.replace("'", '"')
    remaining = _quote_bare_keys(remaining)
    spec: dict[str, Any] = {}
    decoder = json.JSONDecoder()
    while remaining:
        try:
            part, end = decoder.raw_decode(remaining)
        except json.JSONDecodeError:
            break
        if isinstance(part, list):
            spec["options"] = [str(option) for option in part]
        elif isinstance(part, dict):
            spec.update(part)
        remaining = remaining[end:].strip()
    return spec


def _quote_bare_keys(text: str) -> str:
    """Turn `{type: "slider"}` into JSON, leaving the insides of strings alone."""
    pieces = _STRING.split(text)  # odd-numbered pieces are the string literals
    return "".join(
        piece if index % 2 else _BARE_KEY.sub(r'\1"\2":', piece) for index, piece in enumerate(pieces)
    )


def _field_type(spec: dict[str, Any], value: FieldValue) -> tuple[FieldType, list[str]]:
    if "options" in spec:
        return "dropdown", spec["options"]
    declared = spec.get("type")
    if declared in ("string", "text", "number", "integer", "slider", "boolean"):
        return declared, []
    # No (known) type given: go by the value.
    if isinstance(value, bool):
        return "boolean", []
    if isinstance(value, int):
        return "integer", []
    if isinstance(value, float):
        return "number", []
    return ("text" if "\n" in value else "string"), []


# ---- writing ------------------------------------------------------------------


def _coerce(target: FormField, value: FieldValue) -> FieldValue:
    """Check a value from the UI against the field's type, and give it the type the code expects."""
    kind = target.type
    problem = FormError(f"{value!r} is not a valid value for the {kind} field {target.name!r}.")
    if kind in ("string", "text"):
        valid = isinstance(value, str)
    elif kind == "boolean":
        valid = isinstance(value, bool)
    elif kind == "dropdown":
        valid = isinstance(value, str) and (target.allow_input or value in target.options)
        if valid and isinstance(target.value, int | float) and not isinstance(target.value, bool):
            # The choices of `n = 5  # @param [1, 5, 10]` are numbers, not text.
            try:
                value = type(target.value)(value)
            except ValueError:
                raise problem from None
    else:
        valid = isinstance(value, int | float) and not isinstance(value, bool)
        whole_steps = target.step is None or float(target.step).is_integer()
        # A slider over whole numbers keeps the variable an int.
        wants_integer = kind == "integer" or (
            kind == "slider" and isinstance(target.value, int) and whole_steps
        )
        if valid and wants_integer:
            valid = float(value).is_integer()
            value = int(value) if valid else value
    if not valid:
        raise problem
    return value


def _python_literal(value: FieldValue, multiline: bool) -> str:
    if not isinstance(value, str):
        return repr(value)
    if multiline and "\n" in value:
        # A triple-quoted string keeps long text readable in the code view.
        body = value.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
        trailing_backslashes = len(body[:-1]) - len(body[:-1].rstrip("\\"))
        if body.endswith('"') and trailing_backslashes % 2 == 0:
            body = body[:-1] + '\\"'  # a bare quote at the end would run into the closing quotes
        # A line that starts with the cell marker would split the cell when the file
        # is read back; write its "#" as an escape, which Python reads as the same text.
        body = re.sub(r"^# %%", r"\\x23 %%", body, flags=re.MULTILINE)
        return f'"""{body}"""'
    return json.dumps(value, ensure_ascii=False)
