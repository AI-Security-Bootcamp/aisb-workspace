import type { CellState } from "../store";
import { Elapsed } from "../ui/Elapsed";
import { Icon } from "../ui/Icon";
import { ranByAssistant, RUN_STATE_TEXT, type RunState } from "./runState";

/** The run state's glyph: a spinner while running, an icon otherwise. */
export function RunGlyph({ state, size = 14 }: { state: RunState; size?: number }) {
  if (state === "running") return <span className="spinner" aria-hidden="true" />;
  return <Icon name={RUN_STATE_TEXT[state].icon} size={size} />;
}

/**
 * The run state in a word or two: "ran", "running 12s" (if this tab saw the run
 * start; plain "running" if it began before the page loaded), and "by the
 * assistant" when it was the assistant that ran the cell.
 */
export function RunLabel({ state, cell }: { state: RunState; cell: Pick<CellState, "runStartedAt" | "run_by"> }) {
  return (
    <>
      {RUN_STATE_TEXT[state].label}
      {state === "running" && cell.runStartedAt !== null && (
        <>
          {" "}
          <Elapsed since={cell.runStartedAt} />
        </>
      )}
      {ranByAssistant(cell, state) && <span className="run-by"> by the assistant</span>}
    </>
  );
}

/** The run state as a sentence, for tooltips and for cells whose code is out of sight. */
export function runDescription(cell: Pick<CellState, "run_by">, state: RunState): string {
  const description = RUN_STATE_TEXT[state].description;
  return ranByAssistant(cell, state) ? `${description} The assistant ran it.` : description;
}
