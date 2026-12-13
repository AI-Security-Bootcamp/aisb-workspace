import { useState } from "react";
import { useWorkspace } from "../context";
import type { ReviewBy } from "../protocol";
import type { CellState } from "../store";
import { Icon, type IconName } from "../ui/Icon";
import { DiffView } from "./DiffView";

/** How the bar names a change, depending on who made it. */
interface Wording {
  icon: IconName;
  edited: string;
  added: string;
  /** The button that goes back to the cell as it was before the change. */
  revert: string;
  revertTitle: string;
}

const WORDING: Record<ReviewBy, Wording> = {
  assistant: {
    icon: "sparkle",
    edited: "Edited by the assistant",
    added: "Added by the assistant",
    revert: "Revert",
    revertTitle: "Go back to the cell as it was before the assistant's edit",
  },
  outside: {
    icon: "file",
    edited: "Changed outside Workspace",
    added: "Added outside Workspace",
    revert: "Revert",
    revertTitle: "Go back to the cell as it was before the lab file changed",
  },
  outside_conflict: {
    icon: "file",
    edited: "Changed outside Workspace while you were editing",
    added: "Added outside Workspace",
    revert: "Restore mine",
    revertTitle: "Put back what you had typed here, in place of the lab file's version",
  },
};

/**
 * Sits on top of a cell that someone other than the participant changed (the
 * assistant, or another program through the lab file), until the participant
 * has decided about the change: look at it, keep it, or go back.
 */
export function ReviewBar({ cell }: { cell: CellState }) {
  const workspace = useWorkspace();
  const [showingChanges, setShowingChanges] = useState(false);
  const by = cell.review_by ?? "assistant";
  const wording = WORDING[by];
  // A new cell has nothing to go back to: reverting it removes it.
  // (A cell that was merely empty before, such as an answer box, is an edit like any other.)
  const added = cell.review_added;
  return (
    <div className="review">
      <div className="review-bar">
        <span className="review-label">
          <Icon name={wording.icon} size={14} /> {added ? wording.added : wording.edited}
        </span>
        <span className="spacer" />
        {!added && (
          <button
            type="button"
            className="link"
            aria-expanded={showingChanges}
            onClick={() => setShowingChanges(!showingChanges)}
          >
            <Icon name="diff" size={14} /> {showingChanges ? "Hide changes" : "Show changes"}
          </button>
        )}
        <button
          type="button"
          className="link"
          title={added ? "Delete the new cell" : wording.revertTitle}
          onClick={() => workspace.resolveReview(cell.id, false)}
        >
          <Icon name={added ? "trash" : "undo"} size={14} /> {added ? "Remove" : wording.revert}
        </button>
        <button
          type="button"
          className="link"
          title="Accept the change"
          onClick={() => workspace.resolveReview(cell.id, true)}
        >
          <Icon name="check" size={14} /> Keep
        </button>
      </div>
      {showingChanges && !added && <DiffView before={cell.review_baseline ?? ""} after={cell.source} />}
    </div>
  );
}
