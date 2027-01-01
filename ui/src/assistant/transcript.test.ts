import { describe, expect, it } from "vitest";
import type { ChatItem, ToolChatItem } from "../protocol";
import { isThinking, trailSteps, transcriptBlocks } from "./transcript";

const user = (id: string): ChatItem => ({ id, kind: "user", text: "Why?", cell: null });
const says = (id: string, text = "Because.", streaming = false): ChatItem => ({
  id,
  kind: "assistant",
  text,
  streaming,
});
const tool = (id: string, status: ToolChatItem["status"] = "ok"): ToolChatItem => ({
  id,
  kind: "tool",
  name: "read_cells",
  input: {},
  status,
});
const end: ChatItem = { id: "end", kind: "turn_end", duration_ms: 1000, cost_usd: 0.01, interrupted: false };

describe("transcriptBlocks", () => {
  it("gathers consecutive tool calls into one block and keeps messages as they are", () => {
    const question = user("m1");
    const answer = says("m5");

    const blocks = transcriptBlocks([question, tool("m2"), tool("m3"), tool("m4"), answer, end]);

    expect(blocks).toEqual([
      question,
      { kind: "tools", id: "m2", calls: [tool("m2"), tool("m3"), tool("m4")], settled: true },
      answer,
      end,
    ]);
  });

  it("starts a new block of tool calls after the assistant has said something", () => {
    const blocks = transcriptBlocks([tool("m1"), says("m2", "Let me run it."), tool("m3")]);

    expect(blocks.map((block) => (block.kind === "tools" ? block.calls.length : block.kind))).toEqual([
      1,
      "assistant",
      1,
    ]);
  });

  it("leaves the latest block unsettled while nothing has followed it", () => {
    const [block] = transcriptBlocks([tool("m1"), tool("m2", "running")]);

    expect(block).toMatchObject({ kind: "tools", settled: false });
  });

  it("passes over a reply with no text: it neither shows nor splits the tool calls around it", () => {
    const blocks = transcriptBlocks([tool("m1"), says("m2", " "), tool("m3"), says("m4", "", true)]);

    expect(blocks).toEqual([{ kind: "tools", id: "m1", calls: [tool("m1"), tool("m3")], settled: false }]);
  });

  it("keeps a notice from Workspace as a block of its own, which closes the trail before it", () => {
    const notice: ChatItem = { id: "m3", kind: "notice", text: "Workspace was restarted." };

    const blocks = transcriptBlocks([tool("m1"), tool("m2"), notice, user("m4")]);

    expect(blocks.map((block) => block.kind)).toEqual(["tools", "notice", "user"]);
    expect(blocks[0]).toMatchObject({ settled: true });
  });
});

describe("isThinking", () => {
  it.each([
    ["after the question, before anything came back", [user("m1")], true],
    ["between a finished tool call and the next step", [user("m1"), tool("m2")], true],
    ["after a finished piece of text, with the turn still going", [user("m1"), says("m2")], true],
    ["while a tool call is running", [user("m1"), tool("m2", "running")], false],
    ["while the reply is being written", [user("m1"), says("m2", "Bec", true)], false],
  ])("%s: %#", (_, chat, expected) => {
    expect(isThinking(transcriptBlocks(chat), true)).toBe(expected);
  });

  it("is never true when the assistant is not running", () => {
    expect(isThinking(transcriptBlocks([user("m1")]), false)).toBe(false);
  });
});

describe("trailSteps", () => {
  it("puts all subagents on one line, where the first one started", () => {
    const first = { ...tool("m2"), name: "Agent" };
    const second = { ...tool("m4", "running"), name: "Agent" };

    expect(trailSteps([tool("m1"), first, tool("m3"), second])).toEqual([
      tool("m1"),
      { kind: "subagents", id: "m2", calls: [first, second] },
      tool("m3"),
    ]);
  });
});
