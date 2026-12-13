import pytest

from aisb_workspace.labfile.solutions import extract_solutions, replace_definition, resolve_markers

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


def test_resolved_file_is_valid_python_without_markers():
    resolved = resolve_markers(SOLUTION_FILE)

    compile(resolved, "solution.py", "exec")
    assert "SOLUTION" not in resolved
    assert "TODO" not in resolved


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
        # Half-written code that does not parse: found by its layout.
        ("def double(x):\n    return x *\n\n\ncheck(double)", f"{SOLVED}\n\n\ncheck(double)"),
        (
            "def double(\n    x,\n) -> int:\n    if x\n        return\n\ncheck(double)",
            f"{SOLVED}\n\ncheck(double)",
        ),
    ],
    ids=["parses", "decorated", "syntax error", "split signature, syntax error"],
)
def test_a_solution_takes_the_place_of_the_attempt(attempt, expected):
    assert replace_definition(attempt, "double", SOLVED) == expected


@pytest.mark.parametrize(
    "attempt",
    [
        "def triple(x):\n    pass",
        "def triple(x):\n    return x *",
        "class Helper:\n    def double(self):\n        pass",
    ],
    ids=["another name", "another name, syntax error", "only a method of that name"],
)
def test_a_solution_with_nothing_to_replace_is_not_put_anywhere(attempt):
    assert replace_definition(attempt, "double", SOLVED) is None
