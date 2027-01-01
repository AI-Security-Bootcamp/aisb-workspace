"""Reference solutions, read from a lab's `*_solution.py` (or `*_reference.py`) file.

Solution files are the content repository's source of truth. They hold the
answer to each exercise inside marker blocks:

    def roc_curve(scores, labels):
        if "SOLUTION":
            ...the answer...
        else:
            ...what participants start from...

`extract_solutions` resolves those markers and returns every top-level
function, class and variable by name, so that a cell marked
`exercise="roc_curve"` can show the matching answer.
"""

import ast
import io
import tokenize

from .magics import without_magics

# Marker blocks whose `if` body is part of the reference solution.
_KEEP_BODY = {"SOLUTION", "REFERENCE_ONLY", "TEST_FIXTURE"}
# Marker blocks that are dropped entirely.
_DROP = {"SKIP"}


def extract_solutions(solution_source: str) -> dict[str, str]:
    """Map each top-level definition's name to its source, with solution markers resolved.

    A name defined more than once maps to its last definition, the one Python keeps.
    """
    return dict(solution_definitions(solution_source))


def solution_definitions(solution_source: str) -> list[tuple[str, str]]:
    """Every top-level definition as (name, source), in file order, with solution markers resolved."""
    resolved = resolve_markers(solution_source)
    lines = resolved.split("\n")
    definitions: list[tuple[str, str]] = []
    for node in ast.parse(resolved).body:
        names = _defined_names(node)
        if not names:
            continue
        decorators = getattr(node, "decorator_list", [])
        first = min([node.lineno, *(decorator.lineno for decorator in decorators)])
        assert node.end_lineno is not None
        definitions += [(name, "\n".join(lines[first - 1 : node.end_lineno])) for name in names]
    return definitions


def resolve_markers(source: str) -> str:
    """Rewrite `if "SOLUTION":` style blocks to the code the reference solution runs."""
    while True:
        lines = source.split("\n")
        tree = ast.parse(source)
        marker = _first_marker(tree)
        if marker is None:
            return source
        if isinstance(marker, ast.Expr):
            # A bare "SOLUTION" string marks the rest of a function body as the answer.
            replacement: list[str] = []
        elif _marker_name(marker) in _KEEP_BODY:
            replacement = _unwrapped_body(marker, lines, _lines_inside_strings(source))
        else:
            replacement = []
        if not replacement and _alone_in_block(tree, marker):
            # A block cannot be empty: `def f():` with only `if "SKIP":` in it keeps a `pass`.
            replacement = [lines[marker.lineno - 1][: marker.col_offset] + "pass"]
        assert marker.end_lineno is not None
        source = "\n".join([*lines[: marker.lineno - 1], *replacement, *lines[marker.end_lineno :]])


def _marker_name(node: ast.AST) -> str | None:
    test = node.test if isinstance(node, ast.If) else node.value if isinstance(node, ast.Expr) else None
    if isinstance(test, ast.Constant) and isinstance(test.value, str):
        return test.value
    return None


def _first_marker(tree: ast.Module) -> ast.If | ast.Expr | None:
    for node in ast.walk(tree):
        name = _marker_name(node)
        if isinstance(node, ast.If) and name in _KEEP_BODY | _DROP:
            return node
        if isinstance(node, ast.Expr) and name == "SOLUTION":
            return node
    return None


def _alone_in_block(tree: ast.Module, node: ast.stmt) -> bool:
    """Whether `node` is the only statement of a block inside the module (a body, an else)."""
    for parent in ast.walk(tree):
        if parent is tree:
            continue  # a module may be empty
        for _, value in ast.iter_fields(parent):
            if isinstance(value, list) and node in value:
                return len(value) == 1
    return False


def _unwrapped_body(block: ast.If, lines: list[str], inside_strings: set[int]) -> list[str]:
    """The lines of an `if` body, moved out to the indentation of the `if` itself.

    Lines that continue a multi-line string are its text, not code: they stay as they are,
    as do lines indented less than the body (inside brackets, say).
    """
    first, last = block.body[0], block.body[-1]
    assert last.end_lineno is not None
    if first.lineno == block.lineno:
        # The body starts on the marker's own line (`if "SOLUTION": return x * 2`): what
        # follows the colon, at the `if`'s indentation, then any lines the body continues on.
        indent = lines[block.lineno - 1][: block.col_offset]
        after_colon = lines[block.lineno - 1].encode()[first.col_offset :].decode()  # offsets count bytes
        return [indent + after_colon, *lines[block.lineno : last.end_lineno]]
    extra_indent = first.col_offset - block.col_offset
    return [
        line if number in inside_strings or line[:extra_indent].strip() else line[extra_indent:]
        for number, line in enumerate(lines[block.lineno : last.end_lineno], start=block.lineno + 1)
    ]


def _lines_inside_strings(source: str) -> set[int]:
    """The lines (counted from 1) that continue a string begun on an earlier line."""
    inside: set[int] = set()
    f_string_starts: list[int] = []
    for token in tokenize.generate_tokens(io.StringIO(source).readline):
        if token.type == tokenize.STRING:
            inside.update(range(token.start[0] + 1, token.end[0] + 1))
        # Python 3.12 splits f-strings into several tokens.
        elif token.type == getattr(tokenize, "FSTRING_START", None):
            f_string_starts.append(token.start[0])
        elif token.type == getattr(tokenize, "FSTRING_END", None):
            inside.update(range(f_string_starts.pop() + 1, token.end[0] + 1))
    return inside


class NoPlaceForSolution(ValueError):
    """The code has no one place the solution can take; the message says why, for the participant."""


def replace_definition(source: str, name: str, definition: str) -> str:
    """Return `source` with its top-level definition of `name` swapped for `definition`.

    Only what Python's parser identifies is replaced, so the rest of the code is never
    touched. Raises NoPlaceForSolution, and changes nothing, when that is not certain:
    the code does not parse, defines `name` nowhere or more than once at the top level,
    or shares the definition's lines with other code; or the result would not parse.
    """
    # Python ends lines at \r\n, \r or \n; the lines below must be the ones its line numbers count.
    source = source.replace("\r\n", "\n").replace("\r", "\n")
    try:
        # Magic lines (`%matplotlib inline`) are not Python; the stand-ins keep line numbers.
        body = ast.parse(without_magics(source)).body
    except SyntaxError as error:
        raise NoPlaceForSolution(f"the code has a syntax error on line {error.lineno}") from error
    found = [index for index, node in enumerate(body) if name in _defined_names(node)]
    if not found:
        raise NoPlaceForSolution(f"there is no top-level `{name}` to replace")
    if len(found) > 1:
        raise NoPlaceForSolution(f"`{name}` is defined {len(found)} times")
    index = found[0]
    node = body[index]
    decorators = getattr(node, "decorator_list", [])
    first = min([node.lineno, *(decorator.lineno for decorator in decorators)])
    last = node.end_lineno
    assert last is not None
    # Lines are replaced whole, so no other statement may sit on them (`x = 1; double = 2`).
    before = body[index - 1].end_lineno if index > 0 else 0
    after = body[index + 1].lineno if index + 1 < len(body) else None
    if (before or 0) >= first or (after is not None and after <= last):
        raise NoPlaceForSolution(f"`{name}` shares a line with other code")

    lines = source.split("\n")
    result = "\n".join([*lines[: first - 1], *definition.split("\n"), *lines[last:]])
    try:
        ast.parse(without_magics(result))
    except SyntaxError as error:
        raise NoPlaceForSolution("the code would not be valid Python with the solution in it") from error
    return result


def _defined_names(node: ast.stmt) -> list[str]:
    """The names a top-level statement defines: a function, a class, or a plain or annotated variable."""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return [node.name]
    if isinstance(node, ast.Assign):
        return [target.id for target in node.targets if isinstance(target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        return [node.target.id]  # `X: int = 5`
    return []
