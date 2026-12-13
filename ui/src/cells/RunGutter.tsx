import { useWorkspace } from "../context";
import type { CellState } from "../store";
import { Icon } from "../ui/Icon";
import { RunGlyph, RunLabel } from "./RunStatus";
import { RUN_STATE_TEXT, type RunState } from "./runState";

/**
 * The left margin of a code cell: its run state as a glyph and a word. The
 * glyph is also the run button: on hover it turns into "play", or "stop" while
 * the cell is running.
 */
export function RunGutter({ cell, state }: { cell: CellState; state: RunState }) {
  const workspace = useWorkspace();
  const busy = state === "running" || state === "queued";
  const action = busy ? "Interrupt" : "Run this cell (Shift+Enter)";
  return (
    <div className="cell-gutter">
      <button
        type="button"
        className="run-button"
        title={`${RUN_STATE_TEXT[state].description} Click to ${busy ? "interrupt" : "run"}.`}
        aria-label={action}
        onClick={() => (busy ? workspace.interrupt() : workspace.run([cell.id]))}
      >
        <span className="run-glyph">
          <RunGlyph state={state} />
        </span>
        <span className="run-action">
          <Icon name={busy ? "stop" : "play"} size={14} />
        </span>
      </button>
      <span className="run-label" title={RUN_STATE_TEXT[state].description}>
        <RunLabel state={state} cell={cell} />
      </span>
    </div>
  );
}
