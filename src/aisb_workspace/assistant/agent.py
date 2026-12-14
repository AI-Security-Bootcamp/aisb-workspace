"""The built-in assistant: Claude Code, driven through the Claude Agent SDK.

Claude Code runs on this machine as a subprocess. It gets the notebook tools
(see tools.py), which act on the live lab inside this server process, plus its
ordinary file, shell and web tools, limited by policy.py. Its instructions
(prompt.py) make it a mentor rather than a code generator.
"""

import asyncio
import os
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    create_sdk_mcp_server,
    tool,
)

from ..core.session import LabSession
from ..core.terminal import Terminal
from .policy import refusal_for_command, refusal_for_file_edit
from .prompt import system_prompt
from .tools import NotebookTools, ToolResult, ToolSpec
from .transcript import Relay, Transcript

# The SDK warns that pre-approved tools skip `can_use_tool`. That is intended:
# the notebook tools and read-only tools run freely; the rest is checked.
warnings.filterwarnings("ignore", message="can_use_tool will not be invoked")

MCP_SERVER = "notebook"
TOOL_PREFIX = f"mcp__{MCP_SERVER}__"
# Built-in tools that cannot change anything.
READ_ONLY_TOOLS = ["Read", "Glob", "Grep", "WebFetch", "WebSearch"]
# Built-in tools that are checked against policy.py before each use.
CHECKED_TOOLS = ["Edit", "Write", "Bash"]


@dataclass(frozen=True)
class AssistantSettings:
    # "opus" lets Claude Code pick its current Opus model, and lets a host map
    # the name to its provider's model id (ANTHROPIC_DEFAULT_OPUS_MODEL).
    model: str = "opus"
    effort: str = "medium"


class Assistant:
    """One ongoing conversation with Claude Code about the lab."""

    def __init__(
        self, session: LabSession, settings: AssistantSettings | None = None, terminal: Terminal | None = None
    ):
        self._session = session
        self._settings = settings or AssistantSettings()
        # The participant's terminal, which the assistant can read (not type into).
        self._terminal = terminal
        self._tools = NotebookTools(session, terminal)
        self._transcript = Transcript(session.broadcast, self._earlier_chat())
        self._relay = Relay(self._transcript, TOOL_PREFIX)
        self._prompts: asyncio.Queue[str | None] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None
        self._client: ClaudeSDKClient | None = None
        self.running = False

    def snapshot(self) -> dict[str, Any]:
        """What a newly connected browser needs to draw the chat panel."""
        return {"chat": self._transcript.items, "running": self.running, "model": self._settings.model}

    def send(self, text: str, focused_cell: str | None) -> None:
        """Queue a message from the participant; the reply arrives as chat events."""
        self._transcript.add(kind="user", text=text, cell=focused_cell)
        self._prompts.put_nowait(self._with_context(text, focused_cell))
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
        await self.interrupt()  # do not make the participant wait for a turn they are discarding
        await self.close()
        self._transcript.clear()
        self._relay = Relay(self._transcript, TOOL_PREFIX)
        self._remember_chat()

    async def close(self) -> None:
        """End the conversation with Claude Code. Messages still waiting are dropped, not answered."""
        while not self._prompts.empty():
            self._prompts.get_nowait()
        if self._worker and not self._worker.done():
            self._prompts.put_nowait(None)
            await self._worker
        self._tools.close()
        self._tools = NotebookTools(self._session, self._terminal)
        self._set_running(False)

    # ---- the conversation ----

    async def _converse(self) -> None:
        """Own the Claude Code subprocess for the life of the conversation.

        One task connects, sends prompts, reads replies and disconnects: the
        SDK expects all of that to happen in a single task.
        """
        try:
            async with ClaudeSDKClient(self._options()) as client:
                self._client = client
                while (prompt := await self._prompts.get()) is not None:
                    self._relay.begin_turn()
                    await client.query(prompt)
                    async for message in client.receive_response():
                        self._relay.handle(message)
                    self._remember_chat()
                    if self._prompts.empty():
                        self._set_running(False)
        except Exception as error:  # show SDK and CLI failures where the participant is looking
            self._relay.abandon_turn()
            self._transcript.add(kind="error", text=_explain(error))
        finally:
            self._client = None
            self._set_running(False)

    def _options(self) -> ClaudeAgentOptions:
        specs = self._tools.specs()
        return ClaudeAgentOptions(
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": system_prompt(self._session, self._terminal),
            },
            mcp_servers={
                MCP_SERVER: create_sdk_mcp_server(MCP_SERVER, tools=[_sdk_tool(spec) for spec in specs])
            },
            strict_mcp_config=True,
            tools=READ_ONLY_TOOLS + CHECKED_TOOLS,
            allowed_tools=[TOOL_PREFIX + spec.name for spec in specs] + READ_ONLY_TOOLS,
            can_use_tool=self._check_permission,
            # Ignore this machine's Claude Code settings, hooks and CLAUDE.md files, so the
            # assistant behaves the same everywhere and reads the content repository's
            # authoring instructions only if it chooses to.
            setting_sources=[],
            include_partial_messages=True,
            cwd=str(self._session.files.folder),
            model=self._settings.model,
            effort=self._settings.effort,
            cli_path=os.environ.get("CLAUDE_CLI_PATH") or None,
        )

    async def _check_permission(
        self, tool_name: str, tool_input: dict[str, Any], context: Any
    ) -> PermissionResultAllow | PermissionResultDeny:
        """Decide on a tool call that is not pre-approved (see CHECKED_TOOLS)."""
        refusal: str | None = f"The {tool_name} tool is not available here."
        if tool_name == "Bash":
            refusal = refusal_for_command(str(tool_input.get("command", "")))
        elif tool_name in ("Edit", "Write"):
            target = self._session.files.folder / str(tool_input.get("file_path", ""))
            refusal = refusal_for_file_edit(Path(target), self._session.files.lab_path)
        return PermissionResultDeny(message=refusal) if refusal else PermissionResultAllow()

    # ---- the chat across restarts of Workspace ----

    def _earlier_chat(self) -> list[dict[str, Any]]:
        """The conversation from before Workspace was restarted, for the participant to reread.

        The assistant itself starts afresh, so a notice marks where its memory begins.
        """
        earlier = self._session.files.read_state("chat")
        if not (
            isinstance(earlier, list) and all(isinstance(item, dict) and "kind" in item for item in earlier)
        ):
            return []  # nothing saved, or not a chat we understand
        if earlier and earlier[-1]["kind"] != "notice":
            notice = "Workspace was restarted. The assistant does not remember the conversation above."
            earlier.append({"id": f"m{len(earlier) + 1}", "kind": "notice", "text": notice})
        return earlier

    def _remember_chat(self) -> None:
        self._session.files.write_state("chat", self._transcript.items)

    # ---- helpers ----

    def _with_context(self, text: str, focused_cell: str | None) -> str:
        """Prefix the participant's message with what they are looking at."""
        notes = []
        if focused_cell:
            notes.append(f"The participant is looking at: {focused_cell}")
        if self._tools.changed_by_participant:
            changed = ", ".join(sorted(self._tools.changed_by_participant))
            notes.append(f"Cells the participant changed since your last turn: {changed}")
        if not notes:
            return text
        return "<lab_context>\n" + "\n".join(notes) + "\n</lab_context>\n\n" + text

    def _set_running(self, running: bool) -> None:
        if running != self.running:
            self.running = running
            self._session.broadcast({"type": "assistant_state", "running": running})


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
