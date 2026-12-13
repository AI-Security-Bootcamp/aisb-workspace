import { useState } from "react";
import { useWorkspace } from "../context";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";
import { DiffView } from "./DiffView";

/**
 * Sits on top of a cell the assistant changed, until the participant has
 * decided about the change: look at it, keep it, or go back.
 */
export function ReviewBar({ cell }: { cell: CellState }) {
  const workspace = useWorkspace();
  const [showingChanges, setShowingChanges] = useState(false);
  // A cell the assistant added has nothing to go back to: reverting it removes it.
  // (A cell that was merely empty before, such as an answer box, is an edit like any other.)
  const added = cell.added_by_assistant;
  return (
    <div className="review">
      <div className="review-bar">
        <span className="review-label">
          <Icon name="sparkle" size={14} /> {added ? "Added by the assistant" : "Edited by the assistant"}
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
          title={
            added ? "Delete the cell the assistant added" : "Go back to the cell as it was before the assistant's edit"
          }
          onClick={() => workspace.resolveReview(cell.id, false)}
        >
          <Icon name={added ? "trash" : "undo"} size={14} /> {added ? "Remove" : "Revert"}
        </button>
        <button
          type="button"
          className="link"
          title="Accept the assistant's change"
          onClick={() => workspace.resolveReview(cell.id, true)}
        >
          <Icon name="check" size={14} /> Keep
        </button>
      </div>
      {showingChanges && !added && <DiffView before={cell.review_baseline ?? ""} after={cell.source} />}
    </div>
  );
}
