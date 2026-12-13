import { memo } from "react";
import type { Output } from "../protocol";
import type { OutputItem } from "../store";
import { ErrorOutput } from "./ErrorOutput";
import { JupyterOutput } from "./JupyterOutput";
import { LongText } from "./LongText";
import { lineCount, plainTextOf } from "./text";

interface OutputAreaProps {
  outputs: OutputItem[];
  /** While the cell runs, a long text that is cut short follows its newest lines. */
  running: boolean;
  /** The outputs are from an earlier session of Workspace: the cell has not run in this one. */
  old: boolean;
}

/**
 * Everything a cell printed or displayed, in order. Plots, tables, HTML and
 * widgets are shown whole, whatever their size; only a long text is cut short.
 */
export const OutputArea = memo(function OutputArea({ outputs, running, old }: OutputAreaProps) {
  if (outputs.length === 0) return null;

  return (
    <div className={old ? "outputs old" : "outputs"}>
      {old && (
        <div
          className="outputs-old-note"
          title="Workspace kept this output from the last time it ran. Run the cell to produce it afresh."
        >
          Output from an earlier session
        </div>
      )}
      <div className="outputs-content">
        {outputs.map(({ key, output }) => (
          <OutputView key={key} output={output} running={running} />
        ))}
      </div>
    </div>
  );
});

function OutputView({ output, running }: { output: Output; running: boolean }) {
  if (output.output_type === "error") return <ErrorOutput error={output} />;
  const drawn = <JupyterOutput output={output} />;
  const text = plainTextOf(output);
  if (text === null) return drawn;
  return (
    <LongText lines={lineCount(text)} running={running}>
      {drawn}
    </LongText>
  );
}
