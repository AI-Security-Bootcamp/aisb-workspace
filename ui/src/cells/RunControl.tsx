import { useWorkspace } from "../context";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";
import { RunGlyph, RunLabel } from "./RunStatus";
import { RUN_STATE_TEXT, type RunState } from "./runState";

interface RunControlProps {
  cell: CellState;
  state: RunState;
  /** A form's Run button is the main thing on it; a hidden-code row keeps it quiet. */
  prominent?: boolean;
}

/**
 * A Run button with the run state in words beside it, for cells whose code is
 * out of sight (forms, hidden code), where the participant has no editor to
 * press Shift+Enter in.
 */
export function RunControl({ cell, state, prominent = false }: RunControlProps) {
  const workspace = useWorkspace();
  const busy = state === "running" || state === "queued";
  return (
    <span className="run-control">
      {busy ? (
        <button type="button" className="button" onClick={() => workspace.interrupt()}>
          <Icon name="stop" size={13} /> Stop
        </button>
      ) : (
        <button
          type="button"
          className={prominent ? "button primary" : "button"}
          onClick={() => workspace.run([cell.id])}
        >
          <Icon name="play" size={13} /> Run
        </button>
      )}
      <span className={`run-control-state run-${state}`} title={RUN_STATE_TEXT[state].description}>
        <RunGlyph state={state} size={13} />
        {state === "running" ? <RunLabel state={state} cell={cell} /> : RUN_STATE_TEXT[state].description}
      </span>
    </span>
  );
}
