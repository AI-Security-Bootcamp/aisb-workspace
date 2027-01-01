"""The conversation with Claude Code, played by a stand-in for its process."""

import asyncio

import pytest
from claude_agent_sdk import AssistantMessage, CLIConnectionError, ResultMessage, SystemMessage, TextBlock

from aisb_workspace.assistant import agent
from aisb_workspace.assistant.agent import Assistant, AssistantSettings
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import LabSession

from .fakes import FakeKernel


class ClaudeCode:
    """Stands in for ClaudeSDKClient: the test says what arrives from Claude Code."""

    started: list["ClaudeCode"] = []

    def __init__(self, options):
        self.options = options
        self.prompts: list[str] = []
        self.arriving: asyncio.Queue = asyncio.Queue()
        self.started.append(self)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *error):
        return None

    async def query(self, prompt):
        self.prompts.append(prompt)

    async def receive_messages(self):
        while True:
            message = await self.arriving.get()
            if isinstance(message, Exception):
                raise message
            yield message

    def background(self, count: int) -> None:
        tasks = [{"task_id": str(number)} for number in range(count)]
        self.arriving.put_nowait(SystemMessage("background_tasks_changed", {"tasks": tasks}))

    def start_turn(self) -> None:
        self.arriving.put_nowait(SystemMessage("init", {}))

    def finish_turn(self, text: str) -> None:
        self.arriving.put_nowait(AssistantMessage(content=[TextBlock(text)], model="m"))
        self.arriving.put_nowait(
            ResultMessage(
                subtype="success",
                duration_ms=1,
                duration_api_ms=1,
                is_error=False,
                num_turns=1,
                session_id="s",
            )
        )


@pytest.fixture
async def assistant(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "ClaudeSDKClient", ClaudeCode)
    monkeypatch.setattr(ClaudeCode, "started", [])
    path = tmp_path / "day1_workspace.py"
    path.write_text("# %%\n1\n")
    assistant = Assistant(LabSession.open(LabFiles(path), FakeKernel()))
    yield assistant
    await assistant.close()


async def settled() -> None:
    for _ in range(20):
        await asyncio.sleep(0)


def chat(assistant: Assistant) -> list[str]:
    return [item["text"] for item in assistant.snapshot()["chat"] if "text" in item]


async def test_a_message_sent_during_a_turn_claude_code_started_waits_for_its_end(assistant):
    assistant.send("Start it", None)
    await settled()
    [claude] = ClaudeCode.started
    claude.background(1)
    claude.finish_turn("Started")
    await settled()
    assert assistant.snapshot()["background_tasks"] == 1 and not assistant.running

    claude.background(0)
    claude.start_turn()
    await settled()
    assert assistant.running, "Claude Code reports that the task finished"
    assistant.send("What is 2+2?", None)
    await settled()
    assert claude.prompts == ["Start it"]

    claude.finish_turn("It finished")
    await settled()
    assert claude.prompts == ["Start it", "What is 2+2?"] and assistant.running
    claude.finish_turn("4")
    await settled()
    assert chat(assistant) == ["Start it", "Started", "What is 2+2?", "It finished", "4"]
    assert not assistant.running


async def test_another_model_waits_for_the_background_tasks(assistant):
    assistant.send("Start it", None)
    await settled()
    [claude] = ClaudeCode.started
    claude.background(1)
    claude.finish_turn("Started")
    assistant.configure("haiku", "low")
    assistant.send("Still there?", None)
    await settled()
    assert claude.prompts == ["Start it", "Still there?"]

    claude.background(0)
    claude.finish_turn("Yes")
    await settled()
    assistant.send("And now?", None)
    await settled()
    assert [(c.options.model, c.prompts[-1]) for c in ClaudeCode.started] == [
        (AssistantSettings().model, "Still there?"),
        ("haiku", "And now?"),
    ]
    ClaudeCode.started[1].finish_turn("Yes")
    await settled()


async def test_claude_code_ending_between_messages_is_reported_and_the_next_message_starts_it_again(
    assistant,
):
    assistant.send("Hello", None)
    await settled()
    ClaudeCode.started[0].background(1)
    ClaudeCode.started[0].finish_turn("Hi")
    await settled()

    ClaudeCode.started[0].arriving.put_nowait(CLIConnectionError("killed"))
    await settled()
    assert "killed" in chat(assistant)[-1]
    assert assistant.snapshot()["background_tasks"] == 0 and not assistant.running

    assistant.send("Hello again", None)
    await settled()
    ClaudeCode.started[1].finish_turn("Hi")
    await settled()
    assert chat(assistant)[-1] == "Hi"
