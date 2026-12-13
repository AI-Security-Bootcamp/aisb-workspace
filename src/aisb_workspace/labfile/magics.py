"""IPython magics and shell escapes (`%timeit ...`, `!pip install ...`) in cell code.

Cells may contain them, and they are not Python. Tools that parse a cell
(the form reader, the linter) first swap them for something that is.
"""

import ast


def without_magics(source: str) -> str:
    """`source` with magic and shell lines replaced by `pass`, line for line.

    Code that is valid Python already is returned unchanged: a line starting
    with `%` or `!` inside a string, or a continuation line starting with the
    modulo operator, is not a magic.
    """
    try:
        ast.parse(source)
        return source
    except SyntaxError:
        return "\n".join(_without_magic(line) for line in source.split("\n"))


def _without_magic(line: str) -> str:
    code = line.lstrip()
    if not code.startswith(("%", "!")):
        return line
    return line[: len(line) - len(code)] + "pass"  # keep the indentation: the line may sit in a block
