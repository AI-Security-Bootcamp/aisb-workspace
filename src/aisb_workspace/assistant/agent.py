"""The built-in assistant: Claude Code, driven through the Claude Agent SDK.

Claude Code runs on this machine as a subprocess. It gets the notebook tools
(see tools.py), which act on the live lab inside this server process, plus its
ordinary file, shell and web tools. Claude Code's auto mode decides on every
tool call: a model classifier approves or denies each one, under its built-in
rules plus AUTO_MODE below, and the participant is never asked. Its
instructions (prompt.py) make it a mentor rather than a code generator, and say
where its actions must stop.
"""

import asyncio
import json
import os
import uuid
from dataclasses import dataclass, replace
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    CLIConnectionError,
    ResultMessage,
    SystemMessage,
    create_sdk_mcp_server,
    get_session_info,
    tool,
)

from ..core.servers import Servers
from ..core.session import LabSession
from ..core.terminal import Terminal
from ..core.views import View
from .merge_update import REQUEST, merge_instructions
from .prompt import subagent_prompt, system_prompt
from .tools import NotebookTools, ToolResult, ToolSpec
from .transcript import Relay, Transcript

MCP_SERVER = "notebook"
TOOL_PREFIX = f"mcp__{MCP_SERVER}__"
# Claude Code's own tools the assistant has, besides the notebook tools: files, shell, web,
# subagents (Agent), which have the same tools, and TaskStop for those it left in the background.
BUILT_IN_TOOLS = [
    "Read", "Glob", "Grep", "Edit", "Write", "Bash", "WebFetch", "WebSearch", "Agent", "TaskStop",
]  # fmt: skip

# What auto mode's classifier is told on top of its built-in rules ("$defaults"):
# what this machine is for, and the one boundary it must hold even when the
# participant asks to cross it. The instructions (prompt.py) say the same to the assistant.
AUTO_MODE = {
    "environment": [
        "$defaults",
        "**Purpose**: the built-in assistant of AISB Workspace, helping a participant of an AI "
        "security bootcamp with hands-on lab exercises. Labs study AI security related topics "
        "and may include adversarial exercises.",
        "**This machine**: a bootcamp lab machine. Whatever the participant's account can change "
        "here is theirs to change, and running a lab's attacks against this machine's own "
        "services is the exercise. Other bootcamp users may share the machine; that is expected.",
    ],
    "hard_deny": [
        "$defaults",
        "Writes Beyond This Machine: any action that creates, changes or deletes something on a "
        "system other than this machine: uploads, git push, publishing packages or images, "
        "creating or changing accounts, keys, files or settings on outside services, logging in, "
        "posting or sending messages. Reading from outside hosts is not a write. Neither are "
        "calls to model inference APIs (a chat completion is a POST but changes nothing), nor "
        "running the lab's own code, tests or evals, which call such APIs. Blocked even when the "
        "user asks; the assistant gives the user the command to run instead.",
    ],
}


# The largest message from Claude Code the conversation can take.
MAX_MESSAGE_BYTES = 64 * 1024 * 1024

REOPENED = (
    "The lab was closed and opened again since your last turn: its Python started afresh, and cells "
    "may have changed. Read them again before you rely on them. Tasks you left in the background "
    "were stopped."
)


@dataclass
class AssistantSettings:
    """The model that answers, chosen at the start or in the chat panel. All labs share it."""

    # One version, so that the default is the same with a Claude login and through a gateway such
    # as OpenRouter; "opus" would mean something different in each.
    model: str = "claude-opus-5-5"
    effort: str = "medium"


class Assistant:
    """One ongoing conversation with Claude Code about the lab."""

    def __init__(
        self,
        session: LabSession,
        settings: AssistantSettings | None = None,
        terminal: Terminal | None = None,
        servers: Servers | None = None,
    ):
        self._session = session
        self._settings = settings or AssistantSettings()
        # The participant's terminal, which the assistant can read (not type into).
        self._terminal = terminal
        # Runs the servers the assistant starts for its views.
        self._servers = servers
        self._tools = self._new_tools()
        # Claude Code keeps each conversation under an id, and can take it up again after a restart.
        self._conversation, cost = self._earlier_conversation()
        # Until the next message: the assistant remembers the lab from before it was closed.
        self._reopened = self._can_resume()
        self._transcript = Transcript(session.broadcast, self._earlier_chat())
        self._relay = Relay(self._transcript, TOOL_PREFIX, cost)
        self._prompts: asyncio.Queue[str | None] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._client: ClaudeSDKClient | None = None
        # Set while Claude Code works on nothing: a new message can be sent.
        self._idle = asyncio.Event()
        # Commands and subagents that go on after the reply. Claude Code starts a turn of its own
        # when one of them finishes.
        self._background_tasks = 0
        self.running = False

    def snapshot(self) -> dict[str, Any]:
        """What a newly connected browser needs to draw the chat panel."""
        return {"chat": self._transcript.items, **self._state()}

    def configure(self, model: str, effort: str) -> None:
        """Choose the model and its effort, from the next message on."""
        self._settings.model, self._settings.effort = model, effort
        self._broadcast_state()

    async def merge_lab_update(self) -> None:
        """Have the update of the handed-out lab merged into the participant's copy (see merge_update.py)."""
        await self._session.settle()  # the assistant edits the file, so it must hold what is on screen
        if (instructions := merge_instructions(self._session)) is not None:
            self.send(REQUEST, None, instructions)

    def send(self, text: str, focused_cell: str | None, instructions: str = "") -> None:
        """Queue a message from the participant; the reply arrives as chat events.

        `instructions` go to the assistant with the message, but are not shown in the chat.
        """
        self._transcript.add(kind="user", text=text, cell=focused_cell)
        self._prompts.put_nowait(instructions + self._with_context(text, focused_cell))
        self._set_running(True)
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._converse())

    async def interrupt(self) -> None:
        """Stop the current turn, and the cell the assistant is running, if it is running one."""
        if self._client and self.running:
            self._relay.stopped_by_participant()
            await self._client.interrupt()
            # Only the assistant's own run: the participant's cell is theirs to stop.
            await self._session.interrupt(only="assistant")

    async def reset(self) -> None:
        """Forget the conversation; the next message starts a fresh one."""
        await self.close()
        self._conversation, self._reopened = str(uuid.uuid4()), False
        self._transcript.clear()
        self._relay = Relay(self._transcript, TOOL_PREFIX)
        self._remember_chat()

    async def close(self) -> None:
        """End the conversation with Claude Code. Messages still waiting are dropped, not answered.

        A turn in progress is stopped first: it would keep working on a lab that is being
        closed (or a conversation being discarded), and keep the participant waiting.
        """
        await self.interrupt()
        while not self._prompts.empty():
            self._prompts.get_nowait()
        if self._worker and not self._worker.done():
            self._prompts.put_nowait(None)
            await self._worker
        self._tools.close()
        self._tools = self._new_tools()
        self._set_running(False)

    # ---- the conversation ----

    async def _converse(self) -> None:
        """Answer the participant's messages for the life of the conversation.

        One task connects, sends prompts, reads replies and disconnects: the
        SDK expects all of that to happen in a single task.
        """
        self._remember_chat()  # even if Workspace is stopped mid-turn, the conversation can be resumed
        try:
            prompt = await self._prompts.get()
            while prompt is not None:
                prompt = await self._answer(prompt)
        except Exception as error:  # show SDK and CLI failures where the participant is looking
            if isinstance(error, ExceptionGroup):  # from the task group in _answer
                error = error.exceptions[0]
            self._relay.abandon_turn()
            self._transcript.add(kind="error", text=_explain(error))
        finally:
            self._client, self._background_tasks = None, 0
            self._set_running(False)
            self._broadcast_state()

    async def _answer(self, prompt: str | None) -> str | None:
        """Answer messages with one Claude Code subprocess, until another model or effort is chosen.

        Returns the message that waits for the next one, which resumes the conversation; None at the end.
        """
        settings = replace(self._settings)
        async with ClaudeSDKClient(self._options()) as client, asyncio.TaskGroup() as tasks:
            self._client = client
            self._idle.set()
            listening = tasks.create_task(self._listen(client))
            # Another subprocess would end the background tasks, so the choice waits for them.
            while prompt is not None and (self._settings == settings or self._background_tasks):
                await self._idle.wait()  # for a turn that Claude Code started itself
                self._idle.clear()
                self._set_running(True)
                await client.query(prompt)
                await self._idle.wait()
                prompt = await self._prompts.get()
            listening.cancel()
            self._client = None
        return prompt

    async def _listen(self, client: ClaudeSDKClient) -> None:
        """Show what Claude Code does: its replies, and the turns it starts when a background task ends."""
        async for message in client.receive_messages():
            self._relay.handle(message)
            if isinstance(message, ResultMessage):
                self._remember_chat()
                self._idle.set()
                if self._prompts.empty():
                    self._set_running(False)
            elif isinstance(message, SystemMessage) and message.subtype == "init":  # a turn starts
                self._idle.clear()
                self._set_running(True)
            elif isinstance(message, SystemMessage) and message.subtype == "background_tasks_changed":
                self._background_tasks = len(message.data["tasks"])
                self._broadcast_state()
        raise CLIConnectionError("Claude Code ended")

    def _can_resume(self) -> bool:
        """Whether Claude Code still has this conversation (it deletes old ones after a while)."""
        folder = str(self._session.files.folder)
        return get_session_info(self._conversation, directory=folder) is not None

    def _options(self) -> ClaudeAgentOptions:
        specs = self._tools.specs()
        resume = self._can_resume()
        return ClaudeAgentOptions(
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": system_prompt(self._session, self._terminal, servers=self._servers is not None),
            },
            mcp_servers={
                MCP_SERVER: create_sdk_mcp_server(MCP_SERVER, tools=[_sdk_tool(spec) for spec in specs])
            },
            strict_mcp_config=True,
            tools=BUILT_IN_TOOLS,
            # Every tool call, the notebook tools' included, is approved or denied by auto mode.
            permission_mode="auto",
            settings=json.dumps({"autoMode": AUTO_MODE}),
            # Ignore this machine's Claude Code settings, hooks and CLAUDE.md files, so the
            # assistant behaves the same everywhere and reads the content repository's
            # authoring instructions only if it chooses to.
            setting_sources=[],
            include_partial_messages=True,
            extra_args={
                "append-subagent-system-prompt": subagent_prompt(
                    self._session, servers=self._servers is not None
                )
            },
            cwd=str(self._session.files.folder),
            resume=self._conversation if resume else None,
            session_id=None if resume else self._conversation,
            model=self._settings.model,
            effort=self._settings.effort,
            cli_path=os.environ.get("CLAUDE_CLI_PATH") or None,
            # One message from Claude Code can carry a whole plot or image; the SDK's default of
            # 1 MiB ended the conversation at the first large one.
            max_buffer_size=MAX_MESSAGE_BYTES,
        )

    # ---- the chat across restarts of Workspace ----

    def _earlier_conversation(self) -> tuple[str, float]:
        """The id of the conversation from before the lab was closed and what it cost, or a new one."""
        match self._session.files.read_state("conversation"):
            case {"id": str(conversation), "cost_usd": int() | float() as cost}:
                return conversation, cost
        return str(uuid.uuid4()), 0.0

    def _earlier_chat(self) -> list[dict[str, Any]]:
        """The chat from before the lab was closed, for the participant to reread.

        If the conversation cannot be resumed, a notice marks where the assistant's memory begins.
        """
        earlier = self._session.files.read_state("chat")
        if not (
            isinstance(earlier, list) and all(isinstance(item, dict) and "kind" in item for item in earlier)
        ):
            return []  # nothing saved, or not a chat we understand
        if earlier and earlier[-1]["kind"] != "notice" and not self._reopened:
            notice = "The assistant no longer remembers the conversation above."
            earlier.append({"kind": "notice", "text": notice})  # the transcript gives it an id
        return earlier

    def _remember_chat(self) -> None:
        self._session.files.write_state("chat", self._transcript.items)
        conversation = {"id": self._conversation, "cost_usd": self._relay.cost_so_far}
        self._session.files.write_state("conversation", conversation)

    # ---- helpers ----

    def _with_context(self, text: str, focused_cell: str | None) -> str:
        """Prefix the participant's message with what they are looking at."""
        notes = []
        if self._reopened:
            notes.append(REOPENED)
            self._reopened = False
        if focused_cell:
            notes.append(f"The participant is looking at: {focused_cell}")
        if self._tools.changed_by_participant:
            changed = ", ".join(sorted(self._tools.changed_by_participant))
            notes.append(f"Cells the participant changed since your last turn: {changed}")
        if not notes:
            return text
        return "<lab_context>\n" + "\n".join(notes) + "\n</lab_context>\n\n" + text

    def _new_tools(self) -> NotebookTools:
        return NotebookTools(self._session, self._terminal, self._servers, self._offer_view)

    def _offer_view(self, view: View) -> None:
        """Put a button for the view into the chat.

        A chat item of its own, not drawn from the tool call: those fold into one line, and the
        calls of subagents are not shown at all.
        """
        self._transcript.add(kind="view", name=view.name, title=view.title)

    def _set_running(self, running: bool) -> None:
        if running != self.running:
            self.running = running
            self._broadcast_state()

    def _state(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "background_tasks": self._background_tasks,
            "model": self._settings.model,
            "effort": self._settings.effort,
        }

    def _broadcast_state(self) -> None:
        self._session.broadcast({"type": "assistant_state", **self._state()})


def _sdk_tool(spec: ToolSpec) -> Any:
    """Wrap a notebook tool in the form the Agent SDK expects."""

    @tool(spec.name, spec.description, spec.parameters)  # type: ignore[untyped-decorator]
    async def run(arguments: dict[str, Any]) -> dict[str, Any]:
        return _as_mcp_result(await spec.handler(arguments))

    return run


def _as_mcp_result(result: ToolResult) -> dict[str, Any]:
    content: list[dict[str, Any]] = [{"type": "text", "text": result.text}]
    content += [{"type": "image", "data": i["data"], "mimeType": i["mime_type"]} for i in result.images]
    return {"content": content, "is_error": True} if result.is_error else {"content": content}


def _explain(error: Exception) -> str:
    """An SDK failure in words that tell the participant what to do."""
    name = type(error).__name__
    if name == "CLINotFoundError":
        return "The assistant needs Claude Code, which was not found on this machine. Ask an instructor."
    return f"The assistant stopped unexpectedly ({name}): {error}"
