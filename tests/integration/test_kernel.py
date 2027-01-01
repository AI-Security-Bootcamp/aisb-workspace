"""The real kernel and the real linter: the places where Workspace talks to other processes."""

import asyncio
import sys

import pytest

from aisb_workspace.core.document import Cell
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.kernel import JupyterKernel, KernelError
from aisb_workspace.core.lint import lint
from aisb_workspace.core.session import Delays, LabSession

LAB = """\
# %%
import os
print(os.path.basename(__file__), os.path.basename(os.getcwd()))

# %%
from IPython.display import display
handle = display("0%", display_id=True)

# %%
handle.update("100%")

# %%
name = input("Name? ")
print("Hello", name)

# %%
import time
time.sleep(60)

# %%
1 / 0
"""


@pytest.fixture
async def session(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    files = LabFiles(path)
    kernel = JupyterKernel(sys.executable, cwd=files.folder, startup_code=f"__file__ = {str(path)!r}")
    session = LabSession.open(files, kernel, delays=Delays(save=0, lint=0, output=0))
    await session.start()
    yield session
    await session.close()


def text_of(cell):
    return "".join(output.get("text", "") for output in cell.outputs)


async def test_cells_run_in_the_lab_folder_and_know_their_file(session, tmp_path):
    assert session.kernel_status == "idle", session.kernel_message

    assert await session.run_cells(["c01"], "participant")

    assert text_of(session.notebook.get("c01")) == f"day1_workspace.py {tmp_path.name}\n"


async def test_display_updates_and_errors(session):
    assert await session.run_cells(["c02", "c03"], "participant")
    assert session.notebook.get("c02").outputs[0]["data"]["text/plain"] == "'100%'"

    assert not await session.run_cells(["c06"], "participant")
    error = session.notebook.get("c06").outputs[0]
    assert (error["output_type"], error["ename"]) == ("error", "ZeroDivisionError")


async def test_input_is_asked_for_and_answered(session):
    requests = []
    session.subscribe(lambda event: requests.append(event) if event["type"] == "input_request" else None)

    run = asyncio.ensure_future(session.run_cells(["c04"], "participant"))
    async with asyncio.timeout(20):
        while not requests:
            await asyncio.sleep(0.01)
    session.answer_input("Ada")

    assert await run
    assert requests[0]["prompt"] == "Name? "
    assert "Hello Ada" in text_of(session.notebook.get("c04"))


async def test_interrupt_stops_a_running_cell(session):
    run = asyncio.ensure_future(session.run_cells(["c05"], "participant"))
    async with asyncio.timeout(20):
        while session.notebook.get("c05").status != "running":
            await asyncio.sleep(0.01)
    await asyncio.sleep(0.3)  # let the kernel reach the sleep

    await session.interrupt()

    async with asyncio.timeout(20):
        assert not await run
    assert session.notebook.get("c05").outputs[0]["ename"] == "KeyboardInterrupt"


async def test_completion_and_restart(session):
    await session.run_cells(["c01"], "participant")
    completion = await session.editor.complete("os.path.base", 12)
    assert "os.path.basename" in completion["matches"] or "basename" in completion["matches"]

    await session.restart_kernel()

    assert session.kernel_status == "idle"
    assert (await session.editor.complete("os.path.base", 12))["matches"] == []
    # The lab's own file name is known again in the fresh interpreter.
    assert await session.run_cells(["c01"], "participant")


async def test_missing_interpreter_is_a_kernel_error(tmp_path):
    kernel = JupyterKernel(str(tmp_path / "no-such-python"), cwd=tmp_path)

    with pytest.raises(KernelError):
        await kernel.start()


async def test_lint_reports_undefined_names_in_the_right_cell():
    cells = [
        Cell(id="c01", cell_type="code", source="import math\nvalue = 1"),
        Cell(id="c02", cell_type="markdown", source="not code ("),
        Cell(id="c03", cell_type="code", source="%matplotlib inline\nprint(value, math.pi)\nprint(missing)"),
    ]

    diagnostics = await lint(cells)

    assert list(diagnostics) == ["c03"]
    finding = diagnostics["c03"][0]
    assert (finding["line"], finding["column"], finding["severity"]) == (2, 6, "error")
    assert "missing" in finding["message"]


async def test_locate_finds_the_file_and_line_of_an_imported_function(session):
    await session.run_cells(["c02"], "participant")  # imports `display`

    found = await session.editor.locate("display(handle)", 3)

    assert found["path"].endswith("display_functions.py") and found["line"] > 1
    # A name that is defined in the lab itself has no file to open.
    assert await session.editor.locate("handle.update(1)", 2) == {}


async def test_locate_looks_through_a_decorator(session, tmp_path):
    (tmp_path / "helpers.py").write_text(
        "import functools\n\n\ndef report(function):\n    @functools.wraps(function)\n"
        "    def wrapper(*args):\n        return function(*args)\n\n    return wrapper\n\n\n"
        "@report\ndef test_thing():\n    pass\n"
    )
    session.set_source("c01", "from helpers import test_thing", "participant")
    await session.run_cells(["c01"], "participant")

    found = await session.editor.locate("test_thing()", 4)

    assert found["path"].endswith("helpers.py")
    assert found["line"] in (12, 13)  # the decorated test (its decorator line), not the wrapper on line 6

    assert await session.editor.locate("handle.update(1)", 2) == {}


async def until(condition, seconds=20):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


async def test_a_kernel_that_dies_is_noticed(session):
    session.set_source("c01", "import os\nos._exit(1)", "participant")

    assert not await session.run_cells(["c01"], "participant")

    await until(lambda: session.kernel_status == "failed")
    assert session.notebook.get("c01").status == "idle"

    await session.restart_kernel()
    session.set_source("c01", "print('back')", "participant")
    assert await session.run_cells(["c01"], "participant")


async def test_a_message_workspace_cannot_handle_does_not_silence_later_output(session):
    # A comm whose data is not what widgets send used to end the reader of the kernel's output.
    session.set_source(
        "c01", "from comm import create_comm\ncreate_comm(target_name='x').send('hello')", "participant"
    )
    await session.run_cells(["c01"], "participant")

    session.set_source("c01", "print('still here')", "participant")
    assert await session.run_cells(["c01"], "participant")

    assert text_of(session.notebook.get("c01")) == "still here\n"


async def test_output_printed_after_the_cell_finished_still_reaches_the_cell(session):
    code = (
        "import threading, time\n"
        "def later():\n"
        "    time.sleep(0.5)\n"
        "    print('from the thread')\n"
        "threading.Thread(target=later).start()\n"
        "print('started')"
    )
    session.set_source("c01", code, "participant")

    assert await session.run_cells(["c01"], "participant")

    await until(lambda: "from the thread" in text_of(session.notebook.get("c01")))


async def test_a_second_request_for_the_running_cell_waits_and_runs_it_again(session):
    session.set_source("c01", "import time\ntime.sleep(0.5)\nprint('done')", "participant")

    results = await asyncio.gather(
        session.run_cells(["c01"], "participant"), session.run_cells(["c01"], "participant")
    )

    assert results == [True, True]
    assert session.notebook.get("c01").execution_count == 2
