import { type MouseEvent, useEffect, useState } from "react";
import { useWorkspace } from "../context";
import { CodeEditor } from "../editor/CodeEditor";
import { Markdown } from "../markdown/Markdown";
import type { CellState } from "../store";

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

  useEffect(() => {
    if (focusRequest && !cell.locked) setEditing(true);
  }, [focusRequest, cell.locked]);

  if (cell.locked) return <Markdown source={cell.source} />;

  const placeholder = cell.options.placeholder || DEFAULT_PLACEHOLDER;
  // A box the lab's author left for an answer, or a cell the participant added for themselves.
  const caption = cell.options.editable === true ? "Your answer" : "Your notes";

  if (editing) {
    const finish = () => {
      workspace.flushEdits();
      setEditing(false);
    };
    return (
      <div
        className="answer-box editing"
        onBlur={(event) => {
          // Focus moving within the editor (its own widgets) is not leaving it.
          if (!event.currentTarget.contains(event.relatedTarget)) finish();
        }}
      >
        <CodeEditor
          value={cell.source}
          language="markdown"
          label="Text cell (Markdown)"
          placeholder={placeholder}
          autoFocus
          onChange={(source) => workspace.editSource(cell.id, source)}
          onRun={finish}
          onEscape={finish}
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
      className="answer-box"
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
          <Markdown source={cell.source} />
        </>
      )}
    </div>
  );
}
