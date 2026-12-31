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

# Marker blocks whose `if` body is part of the reference solution.
_KEEP_BODY = {"SOLUTION", "REFERENCE_ONLY", "TEST_FIXTURE"}
# Marker blocks that are dropped entirely.
_DROP = {"SKIP"}


def extract_solutions(solution_source: str) -> dict[str, str]:
    """Map each top-level definition's name to its source, with solution markers resolved."""
    resolved = resolve_markers(solution_source)
    lines = resolved.split("\n")
    solutions: dict[str, str] = {}
    for node in ast.parse(resolved).body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            names = [node.name]
        elif isinstance(node, ast.Assign):
            first = node.lineno
            names = [target.id for target in node.targets if isinstance(target, ast.Name)]
        else:
            continue
        assert node.end_lineno is not None
        for name in names:
            solutions[name] = "\n".join(lines[first - 1 : node.end_lineno])
    return solutions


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
    last = block.body[-1]
    assert last.end_lineno is not None
    extra_indent = block.body[0].col_offset - block.col_offset
    first = block.lineno + 1  # the body's first line, counted from 1
    return [
        line if number in inside_strings or line[:extra_indent].strip() else line[extra_indent:]
        for number, line in enumerate(lines[block.lineno : last.end_lineno], start=first)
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
        body = ast.parse(source).body
    except SyntaxError as error:
        raise NoPlaceForSolution(f"the code has a syntax error on line {error.lineno}") from error
    found = [index for index, node in enumerate(body) if _defines(node, name)]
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
        ast.parse(result)
    except SyntaxError as error:
        raise NoPlaceForSolution("the code would not be valid Python with the solution in it") from error
    return result


def _defines(node: ast.stmt, name: str) -> bool:
    """Whether a top-level statement defines `name`: as a function, a class or a plain assignment."""
    if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
        return node.name == name
    if isinstance(node, ast.Assign):
        return any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
    return False
