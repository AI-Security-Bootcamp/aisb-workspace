import { memo, useState } from "react";
import type { Diagnostic } from "../protocol";
import type { CellState, InputRequest } from "../store";
import { CellToolbar } from "./CellToolbar";
import { CodeCell } from "./CodeCell";
import { MarkdownCell } from "./MarkdownCell";
import { RunGutter } from "./RunGutter";
import { runStateOf } from "./runState";

interface CellViewProps {
  cell: CellState;
  isFirst: boolean;
  isLast: boolean;
  hasCodeAbove: boolean;
  diagnostics?: readonly Diagnostic[];
  input: InputRequest | null;
  /** Move focus into the cell whenever this number changes (and is not 0). */
  focusRequest: number;
  onRunAndAdvance(id: string): void;
}

/** One cell of the notebook with what surrounds it: the run state in the margin and the toolbar. */
export const CellView = memo(function CellView(props: CellViewProps) {
  const { cell } = props;
  const [solutionOpen, setSolutionOpen] = useState(false);
  const isCode = cell.cell_type === "code";
  const runState = isCode ? runStateOf(cell) : null;

  const classes = ["cell", cell.cell_type];
  if (runState) classes.push(`run-${runState}`);
  if (cell.locked) classes.push("locked");

  return (
    <div className={classes.join(" ")} data-cell-id={cell.id}>
      {runState ? <RunGutter cell={cell} state={runState} /> : <div className="cell-gutter" />}
      <div className="cell-body">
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
