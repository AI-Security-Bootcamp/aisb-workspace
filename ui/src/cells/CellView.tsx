import { memo, useState } from "react";
import { useAskAssistant } from "../context";
import { PresenceTags } from "../people/PresenceTags";
import type { Diagnostic, Person } from "../protocol";
import { ReviewBar } from "../review/ReviewBar";
import { awaitsReview, type CellState, type InputRequest } from "../store";
import { CellToolbar } from "./CellToolbar";
import { CodeCell } from "./CodeCell";
import { MarkdownCell } from "./MarkdownCell";
import { RunGutter } from "./RunGutter";
import { ranByAssistant, runStateOf } from "./runState";

interface CellViewProps {
  cell: CellState;
  isFirst: boolean;
  isLast: boolean;
  hasCodeAbove: boolean;
  diagnostics?: readonly Diagnostic[];
  input: InputRequest | null;
  /** Move focus into the cell whenever this number changes (and is not 0). */
  focusRequest: number;
  /** Highlight the cell for a moment whenever this number changes (and is not 0). */
  highlight: number;
  onRunAndAdvance(id: string): void;
  /** The others (with two or more people in one Workspace) who are working in this cell. */
  others: readonly Person[];
}

/** One cell of the notebook with what surrounds it: the run state in the margin and the toolbar. */
export const CellView = memo(function CellView(props: CellViewProps) {
  const { cell } = props;
  const [solutionOpen, setSolutionOpen] = useState(false);
  const isCode = cell.cell_type === "code";
  const runState = isCode ? runStateOf(cell) : null;

  // Cell ids are how the participant and the assistant refer to cells, so they only matter with an assistant.
  const showId = useAskAssistant() !== null;
  const underReview = awaitsReview(cell);

  const classes = ["cell", cell.cell_type];
  if (runState) classes.push(`run-${runState}`);
  if (cell.locked) classes.push("locked");
  if (underReview) classes.push("under-review");
  // The review frame's colour says who changed the cell (see review.css).
  if (underReview && cell.review_by?.startsWith("outside")) classes.push("by-outside");
  if (runState && ranByAssistant(cell, runState)) classes.push("by-assistant");

  const cellId = showId && (
    <span className="cell-id" title="This cell's id: how you and the assistant can refer to it">
      {cell.id}
    </span>
  );

  return (
    <div className={classes.join(" ")} data-cell-id={cell.id}>
      {/* A new element each time, so the highlight's animation starts again. */}
      {props.highlight > 0 && <span key={props.highlight} className="cell-highlight" aria-hidden="true" />}
      {runState ? (
        <RunGutter cell={cell} state={runState}>
          {cellId}
          <PresenceTags people={props.others} />
        </RunGutter>
      ) : (
        <div className="cell-gutter">
          {cellId}
          <PresenceTags people={props.others} />
        </div>
      )}
      <div className="cell-body">
        {underReview && <ReviewBar cell={cell} />}
        {runState ? (
          <CodeCell
            cell={cell}
            state={runState}
            diagnostics={props.diagnostics}
            input={props.input}
            focusRequest={props.focusRequest}
            solutionOpen={solutionOpen}
            onCloseSolution={() => setSolutionOpen(false)}
            onRunAndAdvance={props.onRunAndAdvance}
          />
        ) : (
          <MarkdownCell cell={cell} focusRequest={props.focusRequest} />
        )}
      </div>
      {!cell.locked && (
        <CellToolbar
          cell={cell}
          isFirst={props.isFirst}
          isLast={props.isLast}
          hasCodeAbove={props.hasCodeAbove}
          onShowSolution={() => setSolutionOpen(true)}
        />
      )}
    </div>
  );
});
