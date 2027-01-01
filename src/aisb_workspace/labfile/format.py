"""Reading and writing lab files (see docs/FILE-FORMAT.md).

A lab file is a plain Python file in the jupytext "percent" format: `# %%`
marker lines split it into cells, instruction cells are `# %% [markdown]`
comment blocks, and `key=value` pairs on a marker line carry cell options.
An optional YAML header in comments holds lab-wide settings.

This module only converts between text and plain data. It knows nothing about
kernels, outputs or the UI.
"""

import ast
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import yaml

CellType = Literal["code", "markdown"]

# `# %%` followed by whitespace or the end of the line; `# %%timeit` is an ordinary comment.
_MARKER = re.compile(r"^# %%(?P<rest>\s.*|)$")
_MARKDOWN_TAG = re.compile(r"\[(markdown|md)\]")  # a whole word of the marker line
# A line in a code cell that would read back as a cell marker (`# %%`, pasted from VS Code, say)
# is stored with one more backslash after `# ` (`# \%%`), and read back with one fewer: the cell
# stays whole in Workspace and in VS Code, and every line comes back as it was typed.
_CODE_MARKER = re.compile(r"^# (?P<slashes>\\*)%%(?P<rest>\s.*|)$")
_OPTION_KEY = re.compile(r"(\w+)=")  # where an option starts, at a word's start
_HEADER_FENCE = "# ---"
HEADER_KEY = "aisb"


@dataclass
class LabCell:
    """One cell as it is stored in the file."""

    cell_type: CellType
    source: str
    # Options from the marker line, e.g. {"exercise": "roc_curve"}.
    options: dict[str, Any] = field(default_factory=dict)
    # Free text between `# %%` and the options (jupytext calls it the cell title).
    title: str = ""


@dataclass
class LabSettings:
    """Lab-wide settings from the `aisb:` section of the file's header."""

    title: str | None = None
    # File that holds the reference solutions, relative to the lab file.
    solutions: str | None = None
    # Files worth reading alongside the lab (utilities, tests), relative to the lab file.
    files: list[str] = field(default_factory=list)
    # Virtual environment whose Python runs the lab, relative to the repository root.
    python: str | None = None
    # In an answers file: the handed-out lab it was made from (a file next to it), and that lab's
    # version, as git's ID for its content (see core/answers.py).
    copied_from: str | None = None
    copied_version: str | None = None


@dataclass
class LabFile:
    cells: list[LabCell]
    settings: LabSettings = field(default_factory=LabSettings)
    # The header exactly as written, so saving does not rewrite it.
    raw_header: str = ""


class LabFileError(ValueError):
    """The file is not a valid lab file; the message says what to fix."""


def parse_lab(text: str) -> LabFile:
    raw_header, body = _split_header(text)
    return LabFile(cells=_parse_cells(body), settings=_parse_settings(raw_header), raw_header=raw_header)


def serialize_lab(lab: LabFile) -> str:
    text = lab.raw_header
    previous: LabCell | None = None
    for cell in lab.cells:
        if text:
            text += "\n" * (1 + _blank_lines_between(previous, cell))
        text += _serialize_cell(cell)
        previous = cell
    return text + "\n"


# ---- header -------------------------------------------------------------------


def retitled(text: str, title: str) -> str:
    """The lab file `text` with `title` as its title: the header's title line is replaced or added.

    Only that line changes, so the rest of the header (comments included) stays as written.
    """
    return _with_setting(text, "title", title)


def copied(text: str, lab_name: str, version: str) -> str:
    """The answers file for a handed-out lab with the content `text`: the lab, and where it is from.

    The comments at the top of a handed-out lab's header say what that file is, so they are replaced.
    """
    raw_header, body = _split_header(text)
    lines = raw_header.split("\n") if raw_header else [_HEADER_FENCE, f"# {HEADER_KEY}:", _HEADER_FENCE]
    start = next((i for i, line in enumerate(lines) if i and not re.match(r"#\s+#", line)), 1)
    lines[1:start] = [f"# # Answers for the lab {lab_name}. Your work is saved here."]
    text = _with_setting("\n".join(lines) + "\n" + body, "copied_version", version)
    return _with_setting(text, "copied_from", lab_name)


def merged(text: str, version: str) -> str:
    """The answers file `text`, now holding `version` of the lab it was copied from."""
    return _with_setting(text, "copied_version", version)


def with_header_of(other: str, text: str) -> str:
    """The cells of the lab file `text` under the header of `other`."""
    header, _ = _split_header(other)
    return f"{header}\n{_split_header(text)[1]}"


def _with_setting(text: str, name: str, value: str) -> str:
    """The lab file `text` with one setting of its header replaced or added; nothing else changes."""
    line = f"#   {name}: {json.dumps(value, ensure_ascii=False)}"  # a JSON string is a YAML string too
    raw_header, body = _split_header(text)
    if not raw_header:
        return f"{_HEADER_FENCE}\n# {HEADER_KEY}:\n{line}\n{_HEADER_FENCE}\n{body}"
    lines = raw_header.split("\n")
    there = [i for i, existing in enumerate(lines) if re.match(rf"#\s+{name}\s*:", existing)]
    if there:
        lines[there[0]] = line
    elif section := [i for i, existing in enumerate(lines) if existing.rstrip() == f"# {HEADER_KEY}:"]:
        lines.insert(section[0] + 1, line)
    else:
        lines.insert(len(lines) - 1, f"# {HEADER_KEY}:\n{line}")
    result = "\n".join(lines) + "\n" + body
    assert getattr(parse_lab(result).settings, name) == value
    return result


def _split_header(text: str) -> tuple[str, str]:
    """Separate the leading `# ---` ... `# ---` comment block from the cells."""
    lines = text.split("\n")
    if not lines or lines[0].rstrip() != _HEADER_FENCE:
        return "", text
    for end in range(1, len(lines)):
        if lines[end].rstrip() == _HEADER_FENCE:
            return "\n".join(lines[: end + 1]), "\n".join(lines[end + 1 :])
    raise LabFileError(f"The header opened by '{_HEADER_FENCE}' on line 1 is never closed.")


def _parse_settings(raw_header: str) -> LabSettings:
    if not raw_header:
        return LabSettings()
    try:
        header = yaml.safe_load(_uncomment("\n".join(raw_header.split("\n")[1:-1]))) or {}
    except yaml.YAMLError as error:
        raise LabFileError(f"The header is not valid YAML: {error}") from error
    section = header.get(HEADER_KEY) if isinstance(header, dict) else None
    if section is None:
        return LabSettings()
    if not isinstance(section, dict):
        raise LabFileError(f"The header's '{HEADER_KEY}' section must be a set of 'name: value' lines.")
    unknown = sorted(set(section) - set(LabSettings.__dataclass_fields__))
    if unknown:
        raise LabFileError(f"Unknown header setting(s) under '{HEADER_KEY}': {', '.join(unknown)}.")
    for name in ("title", "solutions", "python", "copied_from", "copied_version"):
        if not isinstance(section.get(name, ""), str):
            raise LabFileError(f"The header setting '{name}' must be text.")
    # It names a file next to the answers file. A path could lead anywhere, and is not a file name.
    copied_from = section.get("copied_from")
    if copied_from is not None and (copied_from in ("", ".", "..") or "/" in copied_from):
        raise LabFileError("The header setting 'copied_from' must be the name of a file in the same folder.")
    files = section.get("files", [])
    if not (isinstance(files, list) and all(isinstance(path, str) for path in files)):
        raise LabFileError("The header setting 'files' must be a list of file names.")
    return LabSettings(**section)


# ---- cells --------------------------------------------------------------------


def _parse_cells(text: str) -> list[LabCell]:
    cells: list[LabCell] = []
    marker: str | None = None
    body: list[str] = []

    def flush() -> None:
        source = "\n".join(body).strip("\n")
        if marker is None:
            # Code before the first marker is a cell of its own, if there is any.
            if source.strip():
                cells.append(LabCell("code", _unescape_code(source)))
            return
        is_markdown, title, options = _read_marker(marker)
        cells.append(
            LabCell(
                "markdown" if is_markdown else "code",
                _uncomment(source) if is_markdown else _unescape_code(source),
                options,
                title,
            )
        )

    for line in text.split("\n"):
        match = _MARKER.match(line)
        if match:
            flush()
            marker, body = match.group("rest"), []
        elif marker is not None and _read_marker(marker)[0] and line.strip() and not line.startswith("#"):
            # Code typed under instructions (in another editor, without a `# %%` line of its
            # own) is a code cell, not more instructions: saving would turn it into comments.
            flush()
            marker, body = "", [line]
        else:
            body.append(line)
    flush()
    return cells


def _read_marker(rest: str) -> tuple[bool, str, dict[str, Any]]:
    """Split what follows `# %%` into the Markdown tag, a free-text title and options.

    Only what the format defines is read as such, so free text is kept as written:
    the options are the run of `key=<JSON value>` pairs that ends the line, and the
    tag is `[markdown]` or `[md]` as the last word before them. Everything else is
    the title.
    """
    head, options = _split_options(rest)
    words = head.split()
    is_markdown = bool(words) and _MARKDOWN_TAG.fullmatch(words[-1]) is not None
    if is_markdown:
        head = head.rstrip()[: -len(words[-1])]
    return is_markdown, head.strip(), options


def _split_options(rest: str) -> tuple[str, dict[str, Any]]:
    """The text before the options that end `rest`, and those options; all text if none do.

    Values are JSON (`"name"`, `true`, `3`, `["a", "b"]`), so they may contain spaces.
    The earliest place from which the rest of the line is all options is where they start.
    """
    for match in _OPTION_KEY.finditer(rest):
        start = match.start()
        if start > 0 and not rest[start - 1].isspace():
            continue  # inside a word, as in `a==b`
        options = _options_from(rest, start)
        if options is not None:
            return rest[:start], options
    return rest, {}


def _options_from(rest: str, position: int) -> dict[str, Any] | None:
    """The `key=<JSON value>` pairs from `position` to the end of `rest`; None if anything else is there."""
    decoder = json.JSONDecoder()
    options: dict[str, Any] = {}
    while position < len(rest):
        match = _OPTION_KEY.match(rest, position)
        if match is None:
            return None
        try:
            value, end = decoder.raw_decode(rest, match.end())
        except json.JSONDecodeError:
            return None
        if end < len(rest) and not rest[end].isspace():
            return None  # `x=1a`: not a value followed by the next word
        options[match.group(1)] = value
        position = end
        while position < len(rest) and rest[position].isspace():
            position += 1
    return options


def stored_source(cell_type: CellType, source: str) -> str:
    """The source as the lab file keeps it: what it reads back as after a save.

    The file drops what it cannot hold, such as the blank lines at either end of a
    cell (a final Enter, say) and spaces at the ends of Markdown lines. Comparing
    sources this way keeps such differences from counting as changes.
    """
    [cell] = _parse_cells(_serialize_cell(LabCell(cell_type, source)))
    return cell.source


def _serialize_cell(cell: LabCell) -> str:
    marker = "# %%"
    if cell.title:
        marker += f" {cell.title}"
    if cell.cell_type == "markdown":
        marker += " [markdown]"
    for key, value in cell.options.items():
        marker += f" {key}={json.dumps(value, ensure_ascii=False)}"
    if not cell.source:
        return marker  # an empty cell is just its marker line
    source = _comment(cell.source) if cell.cell_type == "markdown" else _escape_code(cell.source)
    return f"{marker}\n{source}".rstrip("\n")


def _blank_lines_between(previous: LabCell | None, following: LabCell) -> int:
    """Blank lines to write before a cell: what code formatters (black, ruff) would leave.

    They put two blank lines around top-level functions and classes, and treat
    the marker comment as part of the definition below it. Writing the same
    keeps a formatter and Workspace from undoing each other's whitespace.
    """
    if previous is not None and _definition_at(previous, last=True):
        return 2
    return 2 if previous is not None and _definition_at(following, last=False) else 1


def _definition_at(cell: LabCell, last: bool) -> bool:
    """Whether a code cell ends (or starts) with a function or class definition."""
    if cell.cell_type != "code":
        return False
    try:
        body = ast.parse(cell.source).body
    except (SyntaxError, ValueError):  # ValueError: text Python cannot read, such as a lone surrogate
        return False
    return bool(body) and isinstance(
        body[-1 if last else 0], ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef
    )


def _escape_code(source: str) -> str:
    """Code as stored: a marker-like line gets one more backslash (see _CODE_MARKER)."""
    return "\n".join(_escape_marker(line) for line in source.split("\n"))


def _unescape_code(source: str) -> str:
    """Code as typed: an escaped marker-like line loses the backslash it was stored with."""
    return "\n".join(_unescape_marker(line) for line in source.split("\n"))


def _escape_marker(stored_line: str) -> str:
    """A line as stored, with one more backslash if it would otherwise read as a marker (or an escape)."""
    match = _CODE_MARKER.match(stored_line)
    return f"# \\{match['slashes']}%%{match['rest']}" if match else stored_line


def _unescape_marker(stored_line: str) -> str:
    """A stored line without the backslash `_escape_marker` added."""
    match = _CODE_MARKER.match(stored_line)
    return f"# {match['slashes'][1:]}%%{match['rest']}" if match and match["slashes"] else stored_line


def _uncomment(source: str) -> str:
    """Markdown and the header are stored as `# `-prefixed comment lines, escaped like code."""
    return "\n".join(re.sub(r"^# ?", "", _unescape_marker(line)) for line in source.split("\n"))


def _comment(source: str) -> str:
    # A line that would read back as a cell marker ("%% Notes") is stored escaped ("# \\%% Notes").
    return "\n".join(_escape_marker(f"# {line}".rstrip()) for line in source.split("\n"))
