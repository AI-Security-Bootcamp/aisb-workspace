"""The assistant with a real model. Costs money, so it only runs when asked for:

AISB_WORKSPACE_LIVE_ASSISTANT=1 uv run pytest tests/integration/test_assistant_live.py
"""

import asyncio
import os
import sys

import pytest

from aisb_workspace.assistant.agent import Assistant
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.kernel import JupyterKernel
from aisb_workspace.core.session import LabSession

pytestmark = pytest.mark.skipif(
    not os.environ.get("AISB_WORKSPACE_LIVE_ASSISTANT"), reason="set AISB_WORKSPACE_LIVE_ASSISTANT=1 to run"
)

LAB = """\
# %% [markdown]
# ### Exercise 1: Mean suspicion score
#
# Complete `mean_score` so that it returns the average of the scores, and 0.0 for an empty list.


# %% exercise="mean_score"
def mean_score(scores: list[float]) -> float:
    return sum(scores) / len(scores)


assert mean_score([2.0, 4.0]) == 3.0
assert mean_score([]) == 0.0, "an empty list should give 0.0"
print("All tests passed!")
"""


async def test_the_assistant_explains_first_and_edits_only_when_asked(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    files = LabFiles(path)
    session = LabSession.open(files, JupyterKernel(sys.executable, cwd=files.folder))
    await session.start()
    assistant = Assistant(session)
    try:
        await session.run_cells(["c02"], "participant")
        assert session.notebook.get("c02").run_ok is False

        await _turn(session, assistant, "Why did this fail?", focused="c02")
        chat = assistant.snapshot()["chat"]
        assert not [item for item in chat if item["kind"] == "error"], chat
        assert session.notebook.get("c02").review_baseline is None, "an explanation must not edit the cell"
        assert any(item["kind"] == "assistant" and item["text"].strip() for item in chat)

        await _turn(session, assistant, "Please fix it for me.", focused="c02")
        cell = session.notebook.get("c02")
        assert cell.review_baseline is not None, "the fix should be an edit awaiting review"
        assert cell.run_ok is True, "the assistant should have re-run the cell to check its fix"
    finally:
        await assistant.close()
        await session.close()


async def test_the_assistant_remembers_the_conversation_after_a_restart(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)

    async def ask(text: str) -> list[dict]:
        """Open the lab, ask, and close it again, as a Workspace started anew each time would."""
        files = LabFiles(path)
        session = LabSession.open(files, JupyterKernel(sys.executable, cwd=files.folder))
        await session.start()
        assistant = Assistant(session)
        try:
            await _turn(session, assistant, text, focused="c02")
            return assistant.snapshot()["chat"]
        finally:
            await assistant.close()
            await session.close()

    await ask("My favourite word is 'walnut'. Just say OK, without looking at the lab.")
    chat = await ask("What is my favourite word? Answer without looking at the lab.")

    assert not [item for item in chat if item["kind"] in ("error", "notice")], chat
    assert "walnut" in [item for item in chat if item["kind"] == "assistant"][-1]["text"].lower()


async def _turn(session: LabSession, assistant: Assistant, text: str, focused: str) -> None:
    done = asyncio.Event()

    def watch(event):
        if event["type"] == "assistant_state" and not event["running"]:
            done.set()

    session.subscribe(watch)
    assistant.send(text, focused)
    async with asyncio.timeout(300):
        await done.wait()
    session.unsubscribe(watch)
