import type { CellState } from "../store";
import { Elapsed } from "../ui/Elapsed";
import { Icon } from "../ui/Icon";
import { RUN_STATE_TEXT, type RunState } from "./runState";

/** The run state's glyph: a spinner while running, an icon otherwise. */
export function RunGlyph({ state, size = 14 }: { state: RunState; size?: number }) {
  if (state === "running") return <span className="spinner" aria-hidden="true" />;
  return <Icon name={RUN_STATE_TEXT[state].icon} size={size} />;
}

/** "running 12s" if this tab saw the run start; plain "running" if it began before the page loaded. */
export function RunLabel({ state, cell }: { state: RunState; cell: Pick<CellState, "runStartedAt"> }) {
  return (
    <>
      {RUN_STATE_TEXT[state].label}
      {state === "running" && cell.runStartedAt !== null && (
        <>
          {" "}
          <Elapsed since={cell.runStartedAt} />
        </>
      )}
    </>
  );
}
