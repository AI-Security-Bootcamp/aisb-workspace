import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { AutoGrowTextarea } from "../forms/AutoGrowTextarea";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { CellChip } from "./CellChip";

interface ComposerProps {
  /** The assistant is working: it can be stopped, and a message sent now waits its turn. */
  running: boolean;
  /** Whether a message can be sent right now: not while the connection is down. */
  connected: boolean;
  /** The cell the next message will be about, if any. */
  focusedCell: string | null;
  onClearFocusedCell(): void;
  /** Move the cursor into the message box whenever this number changes (and is not 0). */
  focusRequest: number;
  /** Resolves to whether the message was sent. */
  onSend(text: string): Promise<boolean>;
  onStop(): void;
}

/** The message not sent yet: it is still there after the panel was hidden and shown again. */
let unsentDraft = "";

/** Where the participant writes to the assistant. Enter sends; Shift+Enter starts a new line. */
export function Composer(props: ComposerProps) {
  const { running, connected, focusedCell } = props;
  const [draft, setDraft] = useState(() => unsentDraft);
  useEffect(() => {
    unsentDraft = draft;
  }, [draft]);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (props.focusRequest) box.current?.querySelector("textarea")?.focus();
  }, [props.focusRequest]);

  const send = async () => {
    const text = draft.trim();
    // Without a connection the message stays in the box, to be sent when the connection is back.
    if (text === "" || !connected) return;
    setDraft("");
    const sent = await props.onSend(text);
    // It did not get through after all: give the text back, unless something new was typed meanwhile.
    if (!sent) setDraft((current) => (current === "" ? text : current));
  };

  const onKeyDown = (event: KeyboardEvent) => {
    // While an input method is composing a character, Enter belongs to it.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void send();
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
            label={connected ? "Send (Enter)" : "Not connected: your message is kept here"}
            size={15}
            disabled={draft.trim() === "" || !connected}
            onClick={() => void send()}
          />
        )}
      </div>
    </footer>
  );
}
