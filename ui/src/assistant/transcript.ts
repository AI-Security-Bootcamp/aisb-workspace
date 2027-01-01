// The conversation as the chat panel lays it out: messages as they come, and
// each run of tool calls gathered into one block of the activity trail.

import type { ChatItem, ToolChatItem } from "../protocol";

/** Consecutive tool calls. `settled` once the turn has moved on to something else. */
export interface ToolBlock {
  kind: "tools";
  /** The id of the first call: stable while the block grows. */
  id: string;
  calls: ToolChatItem[];
  settled: boolean;
}

export type TranscriptBlock = Exclude<ChatItem, ToolChatItem> | ToolBlock;

export function transcriptBlocks(chat: ChatItem[]): TranscriptBlock[] {
  const blocks: TranscriptBlock[] = [];
  for (const item of chat) {
    // A reply that has no text yet (or never got any) is not worth a place of its own.
    if (item.kind === "assistant" && item.text.trim() === "") continue;
    const last = blocks.at(-1);
    if (item.kind !== "tool") {
      if (last?.kind === "tools") last.settled = true;
      blocks.push(item);
    } else if (last?.kind === "tools") {
      last.calls.push(item);
    } else {
      blocks.push({ kind: "tools", id: item.id, calls: [item], settled: false });
    }
  }
  return blocks;
}

/** One line of the activity trail: a tool call, or all the subagents of its block together. */
export type Step = ToolChatItem | { kind: "subagents"; id: string; calls: ToolChatItem[] };

export function trailSteps(calls: ToolChatItem[]): Step[] {
  const subagents = calls.filter((call) => call.name === "Agent");
  return calls.flatMap((call): Step[] => {
    if (call.name !== "Agent") return [call];
    // They share the line where the first one started.
    return call === subagents[0] ? [{ kind: "subagents", id: call.id, calls: subagents }] : [];
  });
}

/** Whether the assistant is working with nothing on screen to show for it yet. */
export function isThinking(blocks: TranscriptBlock[], running: boolean): boolean {
  if (!running) return false;
  const last = blocks.at(-1);
  if (last?.kind === "assistant") return !last.streaming;
  if (last?.kind === "tools") return !last.calls.some((call) => call.status === "running");
  return true;
}
