// Where a code cell stands: has it run, is it running, and does what ran still
// match what is on screen? One answer, shown the same way everywhere.

import type { CellState } from "../store";
import type { IconName } from "../ui/Icon";

export type RunState = "not_run" | "queued" | "running" | "ok" | "error" | "edited";

type RunFacts = Pick<CellState, "status" | "source" | "executed_source" | "run_ok">;

export function runStateOf(cell: RunFacts): RunState {
  if (cell.status === "running") return "running";
  if (cell.status === "queued") return "queued";
  if (cell.executed_source === null) return "not_run";
  // Edited wins over the outcome of the last run: that outcome is about older code.
  if (cell.executed_source !== cell.source) return "edited";
  // Only a run known to have finished cleanly counts as one: a run that was cut
  // short reports no outcome, and must not read as a success.
  return cell.run_ok === true ? "ok" : "error";
}

/**
 * Whether to say that the assistant ran the cell. Only while the run still
 * describes the cell: not once it has been edited, and not before it has run.
 */
export function ranByAssistant(cell: Pick<CellState, "run_by">, state: RunState): boolean {
  return cell.run_by === "assistant" && state !== "not_run" && state !== "edited";
}

interface RunStateText {
  /** One or two words, for the gutter. */
  label: string;
  /** A full sentence, for tooltips and for cells whose code is hidden. */
  description: string;
  icon: IconName;
}

export const RUN_STATE_TEXT: Record<RunState, RunStateText> = {
  not_run: { label: "not run", description: "Not run yet.", icon: "circle" },
  queued: { label: "queued", description: "Waiting for its turn to run.", icon: "clock" },
  running: { label: "running", description: "Running.", icon: "stop" },
  ok: { label: "ran", description: "Ran without errors.", icon: "check" },
  error: { label: "error", description: "Ran and raised an error.", icon: "x" },
  edited: {
    label: "edited",
    description: "Changed since it last ran: the output is from the older version.",
    icon: "dot",
  },
};
