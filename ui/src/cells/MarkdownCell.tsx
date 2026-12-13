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

/**
 * A text cell. Instructions that came with the lab are locked and only shown.
 * The participant's own text (notes, a written answer) turns into an editor on
 * a click and back into rendered text when focus leaves it.
 */
export function MarkdownCell({ cell, focusRequest }: MarkdownCellProps) {
  const workspace = useWorkspace();
  const [editing, setEditing] = useState(false);

  useEffect(() => {
    if (focusRequest && !cell.locked) setEditing(true);
  }, [focusRequest, cell.locked]);

  if (cell.locked) return <Markdown source={cell.source} />;

  if (editing) {
    const finish = () => {
      workspace.flushEdits();
      setEditing(false);
    };
    return (
      <div
        className="markdown-editor"
        onBlur={(event) => {
          // Focus moving within the editor (its own widgets) is not leaving it.
          if (!event.currentTarget.contains(event.relatedTarget)) finish();
        }}
      >
        <CodeEditor
          value={cell.source}
          language="markdown"
          label="Text cell (Markdown)"
          placeholder="Write here. Markdown formatting works."
          autoFocus
          onChange={(source) => workspace.editSource(cell.id, source)}
          onRun={finish}
          onEscape={finish}
        />
        <div className="markdown-editor-hint">Markdown. Click outside or press Escape when done.</div>
      </div>
    );
  }

  const startEditing = (event: MouseEvent) => {
    // Links, hints (<details>) and selecting text to copy keep working as usual.
    if ((event.target as Element).closest("a, summary, button")) return;
    if (!window.getSelection()?.isCollapsed) return;
    setEditing(true);
  };

  return (
    <div
      className="markdown-editable"
      tabIndex={0}
      title="Click to edit"
      aria-label="Your text. Press Enter to edit."
      onClick={startEditing}
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.target === event.currentTarget) {
          event.preventDefault();
          setEditing(true);
        }
      }}
    >
      {cell.source.trim() === "" ? (
        <p className="markdown-empty">Empty text cell. Click to write.</p>
      ) : (
        <Markdown source={cell.source} />
      )}
    </div>
  );
}
