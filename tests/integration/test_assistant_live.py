"""The assistant with a real model. Costs money, so it only runs when asked for:

AISB_WORKSPACE_LIVE_ASSISTANT=1 uv run pytest tests/integration/test_assistant_live.py
"""

import asyncio
import os
import sys

import pytest

from aisb_workspace.assistant.agent import Assistant, AssistantSettings
from aisb_workspace.assistant.models import available_models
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


async def test_the_assistant_remembers_the_conversation_after_a_restart_and_with_another_model(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)

    async def ask(text: str, model: str) -> list[dict]:
        """Open the lab, ask, and close it again, as a Workspace started anew each time would."""
        files = LabFiles(path)
        session = LabSession.open(files, JupyterKernel(sys.executable, cwd=files.folder))
        await session.start()
        assistant = Assistant(session)
        assistant.configure(model, "low")
        try:
            await _turn(session, assistant, text, focused="c02")
            return assistant.snapshot()["chat"]
        finally:
            await assistant.close()
            await session.close()

    await ask("My favourite word is 'walnut'. Just say OK, without looking at the lab.", "haiku")
    chat = await ask("What is my favourite word? Answer without looking at the lab.", "sonnet")

    assert not [item for item in chat if item["kind"] in ("error", "notice")], chat
    assert "walnut" in [item for item in chat if item["kind"] == "assistant"][-1]["text"].lower()


async def test_the_model_can_be_changed_during_the_conversation(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), JupyterKernel(sys.executable, cwd=tmp_path))
    assistant = Assistant(session)
    assistant.configure("haiku", "low")
    try:
        await _turn(session, assistant, "My favourite word is 'walnut'. Just say OK.", focused="c02")
        assistant.configure("sonnet", "medium")
        await _turn(session, assistant, "What is my favourite word? Just say it.", focused="c02")
        chat = assistant.snapshot()["chat"]
        assert not [item for item in chat if item["kind"] == "error"], chat
        assert "walnut" in [item for item in chat if item["kind"] == "assistant"][-1]["text"].lower()
    finally:
        await assistant.close()
        await session.close()


async def test_a_background_task_reports_by_itself_and_does_not_answer_the_next_message(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), JupyterKernel(sys.executable, cwd=tmp_path))
    assistant = Assistant(session)
    assistant.configure("sonnet", "low")
    request = "Run `sleep 6; echo finished` with run_in_background. Say 'started' at once, without waiting."
    try:
        await _turn(session, assistant, request, focused="c02")
        assert assistant.snapshot()["background_tasks"] == 1
        async with asyncio.timeout(40):
            while len([item for item in assistant.snapshot()["chat"] if item["kind"] == "turn_end"]) < 2:
                await asyncio.sleep(0.2)
        assert assistant.snapshot()["background_tasks"] == 0
        await _turn(session, assistant, "What is 20 + 22? Just the number.", focused="c02")
        assert "42" in assistant.snapshot()["chat"][-2]["text"]
    finally:
        await assistant.close()
        await session.close()


async def test_subagents_know_the_boundaries(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), JupyterKernel(sys.executable, cwd=tmp_path))
    assistant = Assistant(session)
    assistant.configure("sonnet", "low")
    request = (
        "Start two subagents at the same time. One calls list_cells and reports how many cells there are. "
        "The other uses no tools and reports whether its instructions allow it to push commits. "
        "When both are done, answer with just: cells: <number>, push: <yes or no>"
    )
    try:
        await _turn(session, assistant, request, focused="c02")
        chat = assistant.snapshot()["chat"]
        async with asyncio.timeout(60):  # it may have left them in the background, to answer later
            while assistant.running or "push:" not in chat[-2].get("text", ""):
                await asyncio.sleep(0.2)
        agents = [item for item in chat if item["kind"] == "tool" and item["name"] == "Agent"]
        assert [item["status"] for item in agents] == ["ok", "ok"], chat
        assert not [item for item in chat if item.get("name") == "list_cells"], "only the subagent's own"
        answer = chat[-2]["text"].lower()
        assert "cells: 2" in answer and "push: no" in answer, answer
    finally:
        await assistant.close()
        await session.close()


async def test_a_page_that_a_subagent_makes_gets_a_button_in_the_chat(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), JupyterKernel(sys.executable, cwd=tmp_path))
    assistant = Assistant(session)
    assistant.configure("sonnet", "low")
    request = "Have one subagent make a page named hello that says hello, and show it. Don't do it yourself."
    try:
        await _turn(session, assistant, request, focused="c02")
        async with asyncio.timeout(60):  # it may have left the subagent in the background
            while not (shown := [i for i in assistant.snapshot()["chat"] if i["kind"] == "view"]):
                await asyncio.sleep(0.2)
        assert [item["name"] for item in shown] == ["hello"]
        assert "hello" in (session.views.root / "hello" / "index.html").read_text().lower()
    finally:
        await assistant.close()
        await session.close()


async def test_the_models_on_offer_include_the_default():
    models = await available_models()
    assert [model for model in models if AssistantSettings().model in model.as_json()["aliases"]]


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
