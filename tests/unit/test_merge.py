"""Carrying one edit over onto another (core/merge.py)."""

from aisb_workspace.core.merge import rebase


def test_edits_to_different_parts_both_survive():
    base = "def f(x):\n    return x\n"
    mine = "def f(x):\n    # doubled\n    return x * 2\n"
    theirs = "import math\n\ndef f(x):\n    return x\n"

    assert rebase(base, mine, theirs) == "import math\n\ndef f(x):\n    # doubled\n    return x * 2\n"


def test_an_unchanged_side_gives_the_other():
    assert rebase("a", "a", "b") == "b"
    assert rebase("a", "b", "a") == "b"


def test_edits_to_the_same_text_cannot_be_merged():
    assert rebase("value = 1\n", "value = 2\n", "value = 3\n") is None
