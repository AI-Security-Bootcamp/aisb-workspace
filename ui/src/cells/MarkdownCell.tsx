import { type MouseEvent, useEffect, useRef, useState } from "react";
import { useWorkspace } from "../context";
import { CodeEditor } from "../editor/CodeEditor";
import { Markdown } from "../markdown/Markdown";
import { awaitsReview, type CellState } from "../store";

interface MarkdownCellProps {
  cell: CellState;
  /** Start editing whenever this number changes (and is not 0). */
  focusRequest: number;
}

const DEFAULT_PLACEHOLDER = "Write here. Markdown formatting works.";

/**
 * A text cell. Instructions that came with the lab are locked and only shown.
 * The participant's own text (notes, a written answer) sits in a box that
 * looks like a place to write: it turns into an editor on a click and back
 * into rendered text when focus leaves it. While it is empty it shows what the
 * lab's author asks for there (`placeholder`).
 */
export function MarkdownCell({ cell, focusRequest }: MarkdownCellProps) {
  const workspace = useWorkspace();
  const [editing, setEditing] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  // Set when editing ended from the keyboard: the box then takes the focus the editor had.
  const focusBox = useRef(false);

  useEffect(() => {
    if (focusRequest && !cell.locked) setEditing(true);
  }, [focusRequest, cell.locked]);

  // Opening a hint is recorded for the instructors. "toggle" does not bubble, so listen while it descends.
  const instructions = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = instructions.current;
    if (!element) return;
    const onToggle = (event: Event) => {
      const details = event.target as HTMLDetailsElement;
      if (details instanceof HTMLDetailsElement && details.open) {
        const summary = details.querySelector(":scope > summary")?.textContent?.trim() ?? "";
        workspace.noteHintOpened(cell.id, summary);
      }
    };
    element.addEventListener("toggle", onToggle, true);
    return () => element.removeEventListener("toggle", onToggle, true);
  }, [workspace, cell.id, cell.locked]);

  useEffect(() => {
    if (!editing && focusBox.current) box.current?.focus();
    focusBox.current = false;
  }, [editing]);

  if (cell.locked) {
    return (
      <div ref={instructions}>
        <Markdown source={cell.source} />
      </div>
    );
  }

  const placeholder = cell.options.placeholder || DEFAULT_PLACEHOLDER;
  // A box the lab's author left for an answer, or a cell the participant added for themselves.
  const caption = cell.options.editable === true ? "Your answer" : "Your notes";

  if (editing) {
    const finish = () => {
      workspace.flushEdits();
      setEditing(false);
    };
    const finishFromKeyboard = () => {
      focusBox.current = true;
      finish();
    };
    return (
      <div
        className="answer-box editing"
        onBlur={(event) => {
          const wrapper = event.currentTarget;
          // Focus moving within the editor (its own widgets) is not leaving it.
          if (wrapper.contains(event.relatedTarget)) return;
          // Nor is the editor being rebuilt, which takes focus away for an instant (React's
          // StrictMode does that in development): see where focus is once things have settled.
          window.setTimeout(() => {
            if (wrapper.isConnected && !wrapper.contains(document.activeElement)) finish();
          });
        }}
      >
        <CodeEditor
          value={cell.source}
          language="markdown"
          label={`${caption} (Markdown)`}
          placeholder={placeholder}
          autoFocus
          onChange={(source) => workspace.editSource(cell.id, source)}
          onRun={finishFromKeyboard}
          onEscape={finishFromKeyboard}
        />
        <div className="answer-hint">Markdown. Click outside or press Escape when done.</div>
      </div>
    );
  }

  const startEditing = (event: MouseEvent) => {
    // Links, hints (<details>) and selecting text to copy keep working as usual.
    if ((event.target as Element).closest("a, summary, button")) return;
    if (!window.getSelection()?.isCollapsed) return;
    setEditing(true);
  };

  const empty = cell.source.trim() === "";
  return (
    <div
      ref={box}
      className="answer-box"
      // A group, so that a screen reader announces the box and still reads the text inside it.
      role="group"
      tabIndex={0}
      title="Click to edit"
      aria-label={`${caption}. Press Enter to edit.`}
      onClick={startEditing}
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.target === event.currentTarget) {
          event.preventDefault();
          setEditing(true);
        }
      }}
    >
      {empty ? (
        <p className="answer-placeholder">{placeholder}</p>
      ) : (
        <>
          <div className="answer-caption">{caption}</div>
          {/* Text the assistant wrote is not trusted with HTML until the participant has kept it. */}
          <Markdown source={cell.source} untrusted={awaitsReview(cell)} />
        </>
      )}
    </div>
  );
}
