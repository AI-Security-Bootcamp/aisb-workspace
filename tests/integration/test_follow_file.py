"""Following the lab file with the real file watcher."""

import asyncio
import time

from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession

from ..unit.fakes import FakeKernel

LAB = "# %%\nprint('one')\n\n# %%\nprint('two')\n"


async def test_an_edit_by_another_program_reaches_the_session_and_stopping_is_prompt(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)

    async def no_findings(cells):
        return {}

    session = LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0), linter=no_findings)
    reloads: asyncio.Queue[dict] = asyncio.Queue()
    session.subscribe(lambda event: reloads.put_nowait(event) if event["type"] == "lab_reloaded" else None)
    following = asyncio.create_task(session.follow_lab_file())
    await asyncio.sleep(0.3)  # the watcher is up

    # An editor that saves by replacing the file, as many do.
    replacement = tmp_path / "day1_workspace.py.tmp"
    replacement.write_text(LAB.replace("two", "three"))
    replacement.replace(path)

    event = await asyncio.wait_for(reloads.get(), timeout=5)
    assert event["changed"] == ["c02"]
    assert session.notebook.get("c02").source == "print('three')"

    # Workspace's own save is not taken for another program's.
    session.set_source("c01", "print('mine')", "participant")
    await session.settle()
    await asyncio.sleep(0.6)
    assert reloads.empty()

    started = time.monotonic()
    following.cancel()
    await asyncio.gather(following, return_exceptions=True)
    assert time.monotonic() - started < 2
