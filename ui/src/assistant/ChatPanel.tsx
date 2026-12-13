// The conversation with the assistant: what was asked, what it said, and the
// trail of what it did in the lab, with a box to write to it underneath.

import { memo, useDeferredValue, useMemo } from "react";
import { useWorkspace } from "../context";
import { Markdown } from "../markdown/Markdown";
import type { AssistantSnapshot, TurnEndChatItem, UserChatItem } from "../protocol";
import { useFollowBottom } from "../ui/useFollowBottom";
import { CellChip } from "./CellChip";
import { Composer } from "./Composer";
import { splitMentions } from "./mentions";
import { ToolTrail } from "./ToolTrail";
import { isThinking, type TranscriptBlock, transcriptBlocks } from "./transcript";

interface ChatPanelProps {
  assistant: AssistantSnapshot;
  /** The cell the participant was last in: what their next message is about. */
  focusedCell: string | null;
  onClearFocusedCell(): void;
  /** Move the cursor into the message box whenever this number changes (and is not 0). */
  focusRequest: number;
}

export function ChatPanel({ assistant, focusedCell, onClearFocusedCell, focusRequest }: ChatPanelProps) {
  const workspace = useWorkspace();
  const blocks = useMemo(() => transcriptBlocks(assistant.chat), [assistant.chat]);

  // Like a messaging app: stay at the latest message, unless the participant scrolled up to read.
  const { scroller, content, onScroll, follow } = useFollowBottom<HTMLDivElement, HTMLDivElement>();

  const send = (text: string) => {
    follow();
    workspace.chat(text, focusedCell);
  };

  return (
    <div className="chat">
      <div className="chat-scroll" ref={scroller} onScroll={onScroll}>
        <div className="chat-content" ref={content}>
          {blocks.length === 0 && (
            <p className="chat-empty">Ask for an explanation, a hint or a review of your work on this lab.</p>
          )}
          {blocks.map((block) => (
            <BlockView key={block.id} block={block} />
          ))}
          {isThinking(blocks, assistant.running) && (
            <div className="chat-thinking">
              <span className="spinner" aria-hidden="true" /> Thinking…
            </div>
          )}
        </div>
      </div>
      <Composer
        running={assistant.running}
        focusedCell={focusedCell}
        onClearFocusedCell={onClearFocusedCell}
        focusRequest={focusRequest}
        onSend={send}
        onStop={() => workspace.interruptAssistant()}
      />
    </div>
  );
}

function BlockView({ block }: { block: TranscriptBlock }) {
  switch (block.kind) {
    case "user":
      return <UserMessage item={block} />;
    case "assistant":
      return <AssistantMessage text={block.text} streaming={block.streaming} />;
    case "tools":
      return <ToolTrail block={block} />;
    case "error":
      return (
        <div className="chat-error" role="alert">
          {block.text}
        </div>
      );
    case "turn_end":
      return <TurnEnd item={block} />;
    case "notice":
      // Workspace speaking, not the assistant: a line across the conversation.
      return (
        <div className="chat-notice" role="separator">
          <span>{block.text}</span>
        </div>
      );
  }
}

const UserMessage = memo(function UserMessage({ item }: { item: UserChatItem }) {
  return (
    <div className="chat-user">
      {item.cell && (
        <span className="chat-user-cell">
          About <CellChip id={item.cell} />
        </span>
      )}
      <div className="chat-user-text">
        {splitMentions(item.text).map((part, index) =>
          typeof part === "string" ? part : <CellChip key={index} id={part.cell} />,
        )}
      </div>
    </div>
  );
});

const AssistantMessage = memo(function AssistantMessage({ text, streaming }: { text: string; streaming: boolean }) {
  // While text streams in, React may skip intermediate versions rather than render every few characters.
  const shown = useDeferredValue(text);
  return <Markdown source={shown} className="chat-assistant" cellMentions typeset={!streaming} />;
});

/** The quiet line that closes a turn: how long it took and what it cost. */
function TurnEnd({ item }: { item: TurnEndChatItem }) {
  return (
    <div className="chat-turn-end">
      {item.interrupted ? "Stopped" : "Done"} · {formatDuration(item.duration_ms)} · ${item.cost_usd.toFixed(2)}
    </div>
  );
}

function formatDuration(milliseconds: number): string {
  const seconds = Math.round(milliseconds / 1000);
  return seconds < 60 ? `${seconds}s` : `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}
