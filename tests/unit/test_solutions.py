from aisb_workspace.labfile.solutions import extract_solutions, resolve_markers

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
