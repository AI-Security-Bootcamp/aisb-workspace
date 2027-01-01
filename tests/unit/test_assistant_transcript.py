from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    StreamEvent,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from aisb_workspace.assistant.transcript import Relay, Transcript


def stream(event, parent=None):
    return StreamEvent(uuid="u", session_id="s", event=event, parent_tool_use_id=parent)


def result(cost=0.0, is_error=False, text=None, terminal_reason=None, num_turns=1):
    return ResultMessage(
        subtype="success", duration_ms=1200, duration_api_ms=900, is_error=is_error, num_turns=num_turns,
        session_id="s", total_cost_usd=cost, result=text, terminal_reason=terminal_reason,
    )  # fmt: skip


def make_relay():
    events = []
    transcript = Transcript(events.append)
    return transcript, Relay(transcript, "mcp__notebook__"), events


def test_streamed_text_becomes_one_item_updated_by_deltas():
    transcript, relay, events = make_relay()

    relay.handle(stream({"type": "message_start"}))
    relay.handle(stream({"type": "content_block_start", "content_block": {"type": "text"}}))
    relay.handle(stream({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hel"}}))
    relay.handle(stream({"type": "content_block_delta", "delta": {"type": "text_delta", "text": "lo"}}))
    relay.handle(stream({"type": "content_block_stop"}))
    # The complete message repeats the text that was already streamed.
    relay.handle(AssistantMessage(content=[TextBlock(text="Hello")], model="m"))

    assert [(i["kind"], i["text"], i["streaming"]) for i in transcript.items] == [
        ("assistant", "Hello", False)
    ]
    assert [e["text"] for e in events if e["type"] == "chat_delta"] == ["Hel", "lo"]


def test_tool_call_shows_its_input_then_its_result():
    transcript, relay, _ = make_relay()
    call = {"type": "tool_use", "id": "t1", "name": "mcp__notebook__run_cells"}

    relay.handle(stream({"type": "content_block_start", "content_block": call}))
    assert transcript.items[0] == {
        "id": "m1",
        "kind": "tool",
        "name": "run_cells",
        "input": {},
        "status": "running",
    }

    tool_use = ToolUseBlock(id="t1", name="mcp__notebook__run_cells", input={"cell_ids": ["c02"]})
    relay.handle(AssistantMessage(content=[tool_use], model="m"))
    tool_result = ToolResultBlock(
        tool_use_id="t1", content=[{"type": "text", "text": "ok"}, {"type": "image"}]
    )
    relay.handle(UserMessage(content=[tool_result]))

    item = transcript.items[0]
    assert (item["input"], item["status"], item["result"]) == ({"cell_ids": ["c02"]}, "ok", "ok\n[image]")


def test_an_empty_turn_leaves_no_trace():
    transcript, relay, _ = make_relay()
    relay.handle(result(num_turns=0))
    assert transcript.items == []


def test_each_turn_ends_with_its_own_cost():
    transcript, relay, _ = make_relay()

    relay.handle(result(cost=0.10))
    relay.handle(result(cost=0.25))

    costs = [round(item["cost_usd"], 2) for item in transcript.items if item["kind"] == "turn_end"]
    assert costs == [0.10, 0.15]


def test_a_stopped_turn_shows_cancelled_tools_and_no_error():
    transcript, relay, _ = make_relay()
    relay.handle(AssistantMessage(content=[ToolUseBlock(id="t1", name="Bash", input={})], model="m"))
    relay.handle(AssistantMessage(content=[ToolUseBlock(id="t2", name="Bash", input={})], model="m"))

    relay.stopped_by_participant()
    relay.handle(UserMessage(content=[ToolResultBlock(tool_use_id="t1", content="rejected", is_error=True)]))
    relay.handle(result(is_error=True, text="aborted"))

    assert [item["status"] for item in transcript.items if item["kind"] == "tool"] == [
        "cancelled",
        "cancelled",
    ]
    assert not [item for item in transcript.items if item["kind"] == "error"]
    assert transcript.items[-1]["interrupted"] is True


def test_a_failed_turn_shows_the_error():
    transcript, relay, _ = make_relay()

    relay.handle(result(is_error=True, text="Credit balance is too low"))

    assert [(i["kind"], i.get("text")) for i in transcript.items][0] == ("error", "Credit balance is too low")


def test_subagent_chatter_is_not_shown():
    transcript, relay, _ = make_relay()

    relay.handle(stream({"type": "content_block_start", "content_block": {"type": "text"}}, parent="t9"))

    assert transcript.items == []


def test_a_restored_chat_keeps_ids_unique():
    # A chat cleared once and continued: its items are m6 and m7, and the restart notice has no id.
    earlier = [
        {"id": "m6", "kind": "user", "text": "hi"},
        {"id": "m7", "kind": "assistant", "text": "hello"},
        {"kind": "notice", "text": "Workspace was restarted."},
    ]
    transcript = Transcript(lambda event: None, earlier)

    transcript.add(kind="user", text="again")

    assert [item["id"] for item in transcript.items] == ["m6", "m7", "m8", "m9"]


def test_a_turn_that_ended_with_an_error_after_answering_shows_the_error_not_the_answer():
    transcript, relay, events = make_relay()
    message = result(is_error=True, text="Here is my answer.")
    message.errors = ["Auto mode could not check some actions [auto_mode_unchecked]"]

    relay.handle(message)

    [error] = [item for item in transcript.items if item["kind"] == "error"]
    assert error["text"] == "Auto mode could not check some actions [auto_mode_unchecked]"
