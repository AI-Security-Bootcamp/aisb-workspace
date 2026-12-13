import { useRef } from "react";
import { useRevealCell, useWorkspace } from "../context";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";

/**
 * In the top bar while cells hold assistant edits that await a decision: how
 * many, a way to walk through them, and a way to accept them all.
 */
export function ReviewSummary({ cells }: { cells: CellState[] }) {
  const workspace = useWorkspace();
  const revealCell = useRevealCell();
  const lastShown = useRef<string | null>(null);
  const pending = cells.filter((cell) => cell.review_baseline !== null);
  if (pending.length === 0) return null;

  /** The first cell to review, then with each click the next, round and round. */
  const showNext = () => {
    const last = pending.findIndex((cell) => cell.id === lastShown.current);
    const next = pending[(last + 1) % pending.length];
    lastShown.current = next.id;
    revealCell(next.id);
  };

  return (
    <span className="review-summary">
      <button
        type="button"
        className="review-count"
        title="Cells the assistant changed that you have not kept or reverted yet. Click to go to the next one."
        onClick={showNext}
      >
        <Icon name="sparkle" size={13} /> {pending.length} to review
      </button>
      <button
        type="button"
        className="link"
        title="Accept every change the assistant made"
        onClick={() => workspace.keepAllReviews()}
      >
        <Icon name="check" size={13} /> Keep all
      </button>
    </span>
  );
}
