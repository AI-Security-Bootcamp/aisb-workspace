"""Editor help read from the code, and when Workspace falls back on it."""

import sys

import pytest

from aisb_workspace.core.editor_help import EditorHelp
from aisb_workspace.core.runner import KernelState
from aisb_workspace.core.static_help import Source, StaticHelp

from .fakes import FakeKernel

HELPERS = '''\
def tool(x: int, flag: bool = False) -> int:
    """Double x.

    More about it.
    """
    return x * 2
'''
CELLS_ABOVE = [
    "%pip install nothing\nimport json\nfrom helpers import tool\n",
    'def greet(name: str) -> str:\n    """Say hello."""\n    return name\n',
]


@pytest.fixture
def static(tmp_path):
    """Static help for a lab next to a helper module, in this test run's Python."""
    (tmp_path / "helpers.py").write_text(HELPERS)
    help = StaticHelp(sys.executable, tmp_path / "day1_workspace.py", tmp_path)
    yield help
    help.close()


def at_end(code: str) -> Source:
    return Source(CELLS_ABOVE, code, len(code))


async def test_completes_names_imported_and_defined_in_cells_above(static):
    assert await static.complete(at_end("json.du")) == {
        "matches": ["dump", "dumps"],
        "types": ["function", "function"],
        "start": 5,
        "end": 7,
    }
    assert (await static.complete(at_end("gre")))["matches"] == ["greet"]


async def test_private_names_are_offered_only_once_one_is_started(static):
    public = await static.complete(at_end("json."))
    private = await static.complete(at_end("json._"))

    assert not any(name.startswith("_") for name in public["matches"])
    assert private["matches"] and all(name.startswith("_") for name in private["matches"])


async def test_documents_a_function_from_a_cell_above(static):
    assert await static.inspect(Source(CELLS_ABOVE, "greet('a')", 2)) == {
        "found": True,
        "text": "Signature: greet(name: str) -> str\nType:      function\nDocstring:\nSay hello.",
    }


async def test_signature_help_names_the_parameter_being_typed(static):
    reply = await static.signature(at_end("tool(1, "))

    assert reply == {
        "signatures": [
            {
                "label": "tool(x: int, flag: bool=False) -> int",
                "params": ["x: int", "flag: bool=False"],
                "active": 1,
                "doc": "Double x.",
            }
        ]
    }
    assert await static.signature(at_end("tool(1)")) is None  # past the call


async def test_locates_definitions_in_files_but_not_in_the_lab_or_built_ins(static, tmp_path):
    assert await static.locate(Source(CELLS_ABOVE, "tool", 1)) == {
        "path": str(tmp_path / "helpers.py"),
        "line": 1,
    }
    assert await static.locate(Source(CELLS_ABOVE, "greet", 1)) is None
    assert await static.locate(Source(CELLS_ABOVE, "print", 1)) is None


async def test_shell_and_magic_lines_get_no_answer(static):
    assert await static.complete(at_end("!ls")) is None
    assert await static.complete(at_end("%time js")) is None


async def test_an_environment_that_does_not_exist_answers_nothing(tmp_path):
    help = StaticHelp(str(tmp_path / "no-such-python"), tmp_path / "day1_workspace.py", tmp_path)
    try:
        assert await help.complete(Source([], "import js", 9)) is None
    finally:
        help.close()


# ---- falling back from the kernel ----


@pytest.fixture
def kernel():
    return FakeKernel()


def editor(kernel, static, status: str) -> EditorHelp:
    state = KernelState(lambda event: None)
    state.set(status)
    return EditorHelp(
        kernel, state, static, cells_above=lambda cell_id: CELLS_ABOVE if cell_id == "c03" else []
    )


async def test_the_live_kernel_answers_first(kernel, static):
    help = editor(kernel, static, "idle")

    assert (await help.complete("pri", 3, "c03"))["matches"] == ["print"]
    assert await help.inspect("greet", 1, "c03") == {"found": True, "text": "docs"}


async def test_the_code_answers_while_the_kernel_is_busy(kernel, static):
    help = editor(kernel, static, "busy")

    assert (await help.complete("json.du", 7, "c03"))["matches"] == ["dump", "dumps"]
    assert (await help.inspect("greet", 1, "c03"))["text"].startswith("Signature: greet(name: str)")
    assert (await help.locate("tool", 1, "c03"))["line"] == 1
    assert (await help.signature("tool(", 5, "c03"))["signatures"][0]["active"] == 0


async def test_without_static_help_a_busy_kernel_still_answers_nothing(kernel):
    help = editor(kernel, None, "busy")

    assert (await help.complete("json.du", 7, "c03"))["matches"] == []
    assert await help.signature("tool(", 5, "c03") == {"signatures": []}
