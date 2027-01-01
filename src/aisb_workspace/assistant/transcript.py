"""The conversation as the participant sees it, built from what Claude Code reports.

The Agent SDK delivers a turn as a stream of low-level messages. `Relay`
turns them into a short list of chat items (the assistant's text, one item per
tool call, a closing summary) and broadcasts each change, so the chat panel
shows the assistant working, step by step, as it happens.
"""

import itertools
from collections.abc import Callable
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

# One entry in the chat panel. `kind` is "user", "assistant", "tool", "error", "turn_end", "view" or "notice".
ChatItem = dict[str, Any]
Broadcast = Callable[[dict[str, Any]], None]

MAX_RESULT_CHARS = 2000


class Transcript:
    """The chat items so far. Every change is broadcast as an event."""

    def __init__(self, broadcast: Broadcast, earlier_items: list[ChatItem] | None = None):
        self.items: list[ChatItem] = list(earlier_items or [])
        self._broadcast = broadcast
        # New ids follow the largest earlier one: the chat may have been cleared, so the earlier
        # items can be m6 and m7, and counting them would hand out m6 again.
        self._ids = itertools.count(max(map(_number, self.items), default=0) + 1)
        for item in self.items:
            if "id" not in item:
                item["id"] = f"m{next(self._ids)}"

    def add(self, **item: Any) -> ChatItem:
        item["id"] = f"m{next(self._ids)}"
        self.items.append(item)
        self.changed(item)
        return item

    def changed(self, item: ChatItem) -> None:
        self._broadcast({"type": "chat_item", "item": item})

    def append_text(self, item: ChatItem, text: str) -> None:
        item["text"] += text
        self._broadcast({"type": "chat_delta", "id": item["id"], "text": text})

    def clear(self) -> None:
        self.items.clear()
        self._broadcast({"type": "chat_reset"})


def _number(item: ChatItem) -> int:
    """The number in an item's id ("m12" is 12); 0 for an item without one."""
    number = str(item.get("id", ""))[1:]
    return int(number) if number.isdigit() else 0


class Relay:
    """Feeds a conversation's SDK messages into the transcript, turn after turn."""

    def __init__(self, transcript: Transcript, tool_prefix: str, cost_so_far: float = 0.0):
        self._transcript = transcript
        self._tool_prefix = tool_prefix
        self._text: ChatItem | None = None  # the text block being streamed
        self._text_was_streamed = False
        self._tools: dict[str, ChatItem] = {}  # this turn's tool_use id -> its chat item
        self._stopped = False  # the participant pressed Stop during this turn
        # Claude Code reports the conversation's running cost, which goes on when the conversation
        # is resumed; we show each turn's share.
        self.cost_so_far = cost_so_far

    def begin_turn(self) -> None:
        self._tools, self._text, self._stopped = {}, None, False

    def stopped_by_participant(self) -> None:
        """Tool calls cut short from now on are the participant's doing, not failures."""
        self._stopped = True

    def abandon_turn(self) -> None:
        """The conversation broke off mid-turn: nothing that is still open will be finished."""
        if self._text:
            self._text["streaming"] = False
            self._transcript.changed(self._text)
        for item in self._tools.values():
            if item["status"] == "running":
                item["status"] = "cancelled"
                self._transcript.changed(item)
        self.begin_turn()

    def handle(self, message: Any) -> None:
        # Show the main thread only, not the inner chatter of subagents.
        if getattr(message, "parent_tool_use_id", None):
            return
        if isinstance(message, StreamEvent):
            self._on_stream_event(message.event)
        elif isinstance(message, AssistantMessage):
            self._on_assistant_message(message)
        elif isinstance(message, UserMessage):
            self._on_tool_results(message)
        elif isinstance(message, ResultMessage):
            self._on_result(message)

    def _on_stream_event(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "message_start":
            self._text_was_streamed = False
        elif kind == "content_block_start":
            block = event["content_block"]
            if block["type"] == "text":
                self._text = self._transcript.add(kind="assistant", text="", streaming=True)
            elif block["type"] == "tool_use":
                # Show the call as soon as the model starts writing it.
                self._tool_item(block["id"], block["name"])
        elif kind == "content_block_delta" and event["delta"].get("type") == "text_delta" and self._text:
            self._text_was_streamed = True
            self._transcript.append_text(self._text, event["delta"]["text"])
        elif kind == "content_block_stop" and self._text:
            self._text["streaming"] = False
            self._transcript.changed(self._text)
            self._text = None

    def _on_assistant_message(self, message: AssistantMessage) -> None:
        for block in message.content:
            if isinstance(block, ToolUseBlock):
                item = self._tool_item(block.id, block.name)
                item["input"] = block.input
                self._transcript.changed(item)
            elif isinstance(block, TextBlock) and not self._text_was_streamed and block.text.strip():
                self._transcript.add(kind="assistant", text=block.text, streaming=False)

    def _on_tool_results(self, message: UserMessage) -> None:
        if not isinstance(message.content, list):
            return
        for block in message.content:
            if isinstance(block, ToolResultBlock) and block.tool_use_id in self._tools:
                item = self._tools[block.tool_use_id]
                item["result"] = _shortened(_result_text(block.content))
                item["status"] = "ok" if not block.is_error else "cancelled" if self._stopped else "error"
                self._transcript.changed(item)

    def _on_result(self, message: ResultMessage) -> None:
        """The turn is over: close what is still open and add the summary line."""
        interrupted = self._stopped or (message.terminal_reason or "").startswith("aborted")
        for item in self._tools.values():
            if item["status"] == "running":
                item["status"] = "cancelled"
                self._transcript.changed(item)
        if message.is_error and not interrupted:
            # The errors say what went wrong. `result` is the reply itself when the turn ended
            # with an error after answering (auto mode could not check an action, say).
            detail = "; ".join(message.errors or []) or message.result or message.subtype
            self._transcript.add(kind="error", text=detail)
        total_cost = message.total_cost_usd or 0.0
        # Claude Code reports an empty turn of its own after a subagent in the background.
        if message.num_turns > 0 or message.is_error or interrupted:
            self._transcript.add(
                kind="turn_end",
                duration_ms=message.duration_ms,
                cost_usd=max(total_cost - self.cost_so_far, 0.0),
                interrupted=interrupted,
            )
        self.cost_so_far = total_cost
        self.begin_turn()

    def _tool_item(self, tool_use_id: str, name: str) -> ChatItem:
        if tool_use_id not in self._tools:
            self._tools[tool_use_id] = self._transcript.add(
                kind="tool", name=name.removeprefix(self._tool_prefix), input={}, status="running"
            )
        return self._tools[tool_use_id]


def _shortened(text: str) -> str:
    """A long tool result cut to what the chat panel shows, saying so."""
    if len(text) <= MAX_RESULT_CHARS:
        return text
    return f"{text[:MAX_RESULT_CHARS]}\n… [{len(text) - MAX_RESULT_CHARS} more characters not shown]"


def _result_text(content: str | list[dict[str, Any]] | None) -> str:
    """A tool result as text for display; images are named, not included."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = [
        block.get("text", "") if block.get("type") == "text" else f"[{block.get('type')}]"
        for block in content
    ]
    return "\n".join(parts)
