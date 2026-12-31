import pytest

from aisb_workspace.labfile.solutions import (
    NoPlaceForSolution,
    extract_solutions,
    replace_definition,
    resolve_markers,
)

SOLUTION_FILE = '''\
"""
### Exercise 1: Double
"""
import math


def double(x):
    """Double a number."""
    if "SOLUTION":
        # the answer
        return x * 2
    else:
        # TODO: implement
        pass


def area(radius):
    "SOLUTION"
    return math.pi * radius**2


if "TEST_FIXTURE":
    LIMIT = 10
else:
    LIMIT = 0

if "SKIP":
    debug = True


@decorated
class Monitor:
    def score(self):
        if "SOLUTION":
            return 1


def test_double(solution):
    assert solution(2) == 4
'''


def test_solutions_are_extracted_by_name_with_markers_resolved():
    solutions = extract_solutions(SOLUTION_FILE)

    assert solutions["double"] == (
        'def double(x):\n    """Double a number."""\n    # the answer\n    return x * 2'
    )
    assert solutions["area"] == "def area(radius):\n    return math.pi * radius**2"
    assert solutions["LIMIT"] == "LIMIT = 10"
    assert solutions["Monitor"].startswith("@decorated\nclass Monitor:")
    assert "debug" not in solutions


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ('def f(x):\n    if "SOLUTION": return x * 2\n    else: pass\n', "def f(x):\n    return x * 2"),
        (
            'def f(x):\n    y = 1\n    if "SOLUTION": return x * y\n    else: pass\n',
            "def f(x):\n    y = 1\n    return x * y",
        ),
    ],
    ids=["alone", "after another statement"],
)
def test_an_answer_on_the_markers_own_line_is_kept(source, expected):
    assert extract_solutions(source) == {"f": expected}


def test_annotated_variables_are_solutions_too():
    assert extract_solutions("THRESHOLD: float = 0.7\nOTHER = 1\n") == {
        "THRESHOLD": "THRESHOLD: float = 0.7",
        "OTHER": "OTHER = 1",
    }
    assert replace_definition("THRESHOLD: float = 0.0\n", "THRESHOLD", "THRESHOLD: float = 0.7") == (
        "THRESHOLD: float = 0.7\n"
    )


def test_a_solution_goes_into_a_cell_with_a_magic_line():
    attempt = "%matplotlib inline\ndef f():\n    pass\n"
    assert replace_definition(attempt, "f", "def f():\n    return 1") == (
        "%matplotlib inline\ndef f():\n    return 1\n"
    )


def test_resolved_file_is_valid_python_without_markers():
    resolved = resolve_markers(SOLUTION_FILE)

    compile(resolved, "solution.py", "exec")
    assert "SOLUTION" not in resolved
    assert "TODO" not in resolved


def test_a_block_left_empty_by_a_dropped_marker_keeps_a_pass():
    source = 'def only_debugging():\n    if "SKIP":\n        print("debug")\n\n\ndef f():\n    return 1\n'

    resolved = resolve_markers(source)

    assert resolved.startswith("def only_debugging():\n    pass\n")
    assert extract_solutions(source)["f"] == "def f():\n    return 1"


def test_text_inside_a_multi_line_string_is_kept_as_written():
    source = (
        "def make_prompt():\n"
        '    if "SOLUTION":\n'
        '        return """Check this code:\n'
        "def f(x):\n"
        "    if x:\n"
        "        return 1\n"
        '"""\n'
        "    else:\n"
        "        pass\n"
    )

    namespace: dict = {}
    exec(resolve_markers(source), namespace)

    assert namespace["make_prompt"]() == "Check this code:\ndef f(x):\n    if x:\n        return 1\n"


def test_file_without_markers_is_unchanged():
    source = "def f():\n    return 1\n"

    assert resolve_markers(source) == source
    assert extract_solutions(source) == {"f": "def f():\n    return 1"}


# ---- putting a solution in place of the participant's attempt ----

SOLVED = "def double(x):\n    return x * 2"


@pytest.mark.parametrize(
    ("attempt", "expected"),
    [
        # The definition is swapped; what is around it stays.
        (
            "import math\n\n\ndef double(x):\n    pass\n\n\ncheck(double)",
            f"import math\n\n\n{SOLVED}\n\n\ncheck(double)",
        ),
        # Decorators belong to the definition.
        ("@cache\ndef double(x):\n    pass\n\nprint(1)", f"{SOLVED}\n\nprint(1)"),
        # A docstring whose lines start at the margin is still part of the function.
        (
            'def double(x):\n    """Twice x.\n\nMore.\n"""\n    pass\nprint(1)',
            f"{SOLVED}\nprint(1)",
        ),
        # A signature over several lines.
        ("def double(\n    x,\n) -> int:\n    pass\n\ncheck(double)", f"{SOLVED}\n\ncheck(double)"),
        # Lines that Python ends with \r\n or a lone \r count as it counts them.
        ("x = 1\r\ndef double(x):\r\n    pass\r\ncheck(double)", f"x = 1\n{SOLVED}\ncheck(double)"),
        ("x = 1\rdef double(x):\r    pass\rcheck(double)", f"x = 1\n{SOLVED}\ncheck(double)"),
    ],
    ids=["parses", "decorated", "docstring at the margin", "split signature", "CRLF", "CR"],
)
def test_a_solution_takes_the_place_of_the_attempt(attempt, expected):
    assert replace_definition(attempt, "double", SOLVED) == expected


@pytest.mark.parametrize(
    ("attempt", "reason"),
    [
        ("def double(x):\n    return x *\n\ncheck(double)", "syntax error on line 2"),
        ("def triple(x):\n    pass", "no top-level `double`"),
        ("class Helper:\n    def double(self):\n        pass", "no top-level `double`"),
        ("def double(x):\n    pass\n\ndef double(x):\n    return x", "defined 2 times"),
        ("x = 1; double = None\n", "shares a line"),
    ],
    ids=["syntax error", "another name", "only a method of that name", "defined twice", "shared line"],
)
def test_a_solution_is_put_nowhere_unless_its_place_is_certain(attempt, reason):
    with pytest.raises(NoPlaceForSolution, match=reason):
        replace_definition(attempt, "double", SOLVED)


def test_a_solution_that_would_break_the_code_is_not_put_in():
    with pytest.raises(NoPlaceForSolution, match="would not be valid Python"):
        replace_definition("def double(x):\n    pass", "double", "def double(x)\n    return x * 2")
