import { useState } from "react";
import { useAskAssistant, useWorkspace } from "../context";
import type { CellState } from "../store";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { Popover } from "../ui/Popover";

interface CellToolbarProps {
  cell: CellState;
  isFirst: boolean;
  isLast: boolean;
  /** Whether there is a code cell above this one. */
  hasCodeAbove: boolean;
  onShowSolution(): void;
}

/** The actions on one cell, shown at its top right corner while it is hovered or has focus. */
export function CellToolbar({ cell, isFirst, isLast, hasCodeAbove, onShowSolution }: CellToolbarProps) {
  const workspace = useWorkspace();
  const ask = useAskAssistant();
  const [confirmingReset, setConfirmingReset] = useState(false);
  const isCode = cell.cell_type === "code";
  return (
    <div // Shown for as long as its dialog is open, so that focus can come back to it afterwards.
      className={confirmingReset ? "cell-toolbar pinned" : "cell-toolbar"}
      role="toolbar"
      aria-label="Cell actions"
    >
      {isCode && (
        <>
          <button
            type="button"
            className="tool text"
            title="Run this cell (Shift+Enter)"
            onClick={() => workspace.run([cell.id])}
          >
            <Icon name="play" size={13} /> Run
          </button>
          <button
            type="button"
            className="tool text"
            title="Run the cells above this one that have not run yet or have changed, so this cell can build on them. This cell itself is not run."
            disabled={!hasCodeAbove}
            onClick={() => workspace.runAbove(cell.id)}
          >
            <Icon name="playAll" size={13} /> Run above
          </button>
        </>
      )}
      {ask && (
        <button
          type="button"
          className="tool text assistant"
          title="Ask the assistant about this cell"
          onClick={() => ask(cell.id)}
        >
          <Icon name="sparkle" size={14} /> Ask
        </button>
      )}
      <IconButton
        className="tool"
        icon="up"
        label="Move up"
        size={14}
        disabled={isFirst}
        onClick={() => workspace.moveCell(cell.id, -1)}
      />
      <IconButton
        className="tool"
        icon="down"
        label="Move down"
        size={14}
        disabled={isLast}
        onClick={() => workspace.moveCell(cell.id, 1)}
      />
      <IconButton
        className="tool"
        icon="trash"
        label="Delete cell"
        size={14}
        onClick={() => void workspace.deleteCell(cell.id)}
      />
      {(cell.has_solution || cell.has_original) && (
        <Popover
          className="menu"
          trigger={(open, toggle) => (
            <IconButton
              className="tool"
              icon="more"
              label="More"
              size={14}
              aria-expanded={open}
              aria-haspopup="menu"
              onClick={toggle}
            />
          )}
        >
          {(close) => (
            <div role="menu">
              {cell.has_original && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    close();
                    setConfirmingReset(true);
                  }}
                >
                  Reset to original
                </button>
              )}
              {cell.has_solution && (
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    close();
                    onShowSolution();
                  }}
                >
                  Show reference solution
                </button>
              )}
            </div>
          )}
        </Popover>
      )}
      {confirmingReset && (
        <ConfirmDialog
          title="Reset this cell to its original?"
          confirmLabel="Reset"
          onCancel={() => setConfirmingReset(false)}
          onConfirm={() => {
            setConfirmingReset(false);
            workspace.resetCell(cell.id);
          }}
        >
          <p>
            The cell&apos;s current code is replaced with the code the lab was handed out with. Undo brings your version
            back.
          </p>
        </ConfirmDialog>
      )}
    </div>
  );
}
