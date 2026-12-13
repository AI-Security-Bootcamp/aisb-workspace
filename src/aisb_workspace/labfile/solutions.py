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
        marker = _first_marker(ast.parse(source))
        if marker is None:
            return source
        if isinstance(marker, ast.Expr):
            # A bare "SOLUTION" string marks the rest of a function body as the answer.
            replacement: list[str] = []
        else:
            replacement = _unwrapped_body(marker, lines) if _marker_name(marker) in _KEEP_BODY else []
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


def _unwrapped_body(block: ast.If, lines: list[str]) -> list[str]:
    """The lines of an `if` body, moved out to the indentation of the `if` itself."""
    last = block.body[-1]
    assert last.end_lineno is not None
    extra_indent = block.body[0].col_offset - block.col_offset
    body = lines[block.lineno : last.end_lineno]
    # Lines indented less than the body (text inside a multi-line string) stay as they are.
    return [line if line[:extra_indent].strip() else line[extra_indent:] for line in body]


def replace_definition(source: str, name: str, definition: str) -> str:
    """Return `source` with its top-level definition of `name` swapped for `definition`.

    If `source` does not define `name` (or does not parse), the definition is added at the end.
    """
    try:
        body = ast.parse(source).body
    except SyntaxError:
        body = []
    lines = source.split("\n")
    for node in body:
        is_definition = (
            isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and node.name == name
        )
        is_assignment = isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in node.targets
        )
        if is_definition or is_assignment:
            decorators = getattr(node, "decorator_list", [])
            first = min([node.lineno, *(d.lineno for d in decorators)])
            assert node.end_lineno is not None
            return "\n".join([*lines[: first - 1], *definition.split("\n"), *lines[node.end_lineno :]])
    return f"{source.rstrip()}\n\n\n{definition}".lstrip("\n")
