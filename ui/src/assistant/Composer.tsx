import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { AutoGrowTextarea } from "../forms/AutoGrowTextarea";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { CellChip } from "./CellChip";

interface ComposerProps {
  /** The assistant is working: it can be stopped, and a message sent now waits its turn. */
  running: boolean;
  /** The cell the next message will be about, if any. */
  focusedCell: string | null;
  onClearFocusedCell(): void;
  /** Move the cursor into the message box whenever this number changes (and is not 0). */
  focusRequest: number;
  onSend(text: string): void;
  onStop(): void;
}

/** Where the participant writes to the assistant. Enter sends; Shift+Enter starts a new line. */
export function Composer(props: ComposerProps) {
  const { running, focusedCell } = props;
  const [draft, setDraft] = useState("");
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (props.focusRequest) box.current?.querySelector("textarea")?.focus();
  }, [props.focusRequest]);

  const send = () => {
    const text = draft.trim();
    if (text === "") return;
    props.onSend(text);
    setDraft("");
  };

  const onKeyDown = (event: KeyboardEvent) => {
    // While an input method is composing a character, Enter belongs to it.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  };

  return (
    <footer className="composer">
      {focusedCell && (
        <div className="composer-context" title="The assistant is told which cell your message is about">
          About <CellChip id={focusedCell} />
          <IconButton
            className="composer-context-clear"
            icon="x"
            label="Do not tie the message to a cell"
            size={11}
            onClick={props.onClearFocusedCell}
          />
        </div>
      )}
      <div className="composer-box" ref={box}>
        <AutoGrowTextarea
          value={draft}
          rows={2}
          aria-label="Message to the assistant"
          placeholder={running ? "Add a message: it is answered next" : "Ask about the lab"}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
        />
        {running && (
          <button type="button" className="composer-button stop" title="Stop the assistant" onClick={props.onStop}>
            <Icon name="stop" size={13} /> Stop
          </button>
        )}
        {(!running || draft.trim() !== "") && (
          <IconButton
            className="composer-button send"
            icon="send"
            label="Send (Enter)"
            size={15}
            disabled={draft.trim() === ""}
            onClick={send}
          />
        )}
      </div>
    </footer>
  );
}
