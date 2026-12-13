import { memo, useEffect, useState } from "react";
import type { OutputItem } from "../store";
import { useFollowBottom } from "../ui/useFollowBottom";
import { ErrorOutput } from "./ErrorOutput";
import { JupyterOutput } from "./JupyterOutput";

/**
 * Output taller than this (in pixels) scrolls inside an area of its own until
 * "Show all" is chosen. The area itself is lower (see `.outputs-scroll.collapsed`),
 * so that an output only a little over the limit, such as one large plot, is left alone.
 */
const TALL_OUTPUT = 640;

interface OutputAreaProps {
  outputs: OutputItem[];
  /** While the cell runs, a collapsed area follows new output like a terminal. */
  running: boolean;
  /** The outputs are from an earlier session of Workspace: the cell has not run in this one. */
  old: boolean;
}

/** Everything a cell printed or displayed, in order. */
export const OutputArea = memo(function OutputArea({ outputs, running, old }: OutputAreaProps) {
  const [expanded, setExpanded] = useState(false);
  const [tall, setTall] = useState(false);
  const hasOutput = outputs.length > 0;

  const { scroller, content, onScroll, follow } = useFollowBottom<HTMLDivElement, HTMLDivElement>({
    enabled: running,
    attached: hasOutput,
    // Outputs draw themselves asynchronously (images load, renderers arrive), so the height is watched.
    onResize: (element) => setTall(element.offsetHeight > TALL_OUTPUT),
  });

  // Each new run follows its output again, even if the last one was scrolled away from.
  useEffect(() => {
    if (running) follow();
  }, [running, follow]);

  if (!hasOutput) return null;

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
      <div
        ref={scroller}
        className={tall && !expanded ? "outputs-scroll collapsed" : "outputs-scroll"}
        onScroll={onScroll}
      >
        <div ref={content}>
          {outputs.map(({ key, output }) =>
            output.output_type === "error" ? (
              <ErrorOutput key={key} error={output} />
            ) : (
              <JupyterOutput key={key} output={output} />
            ),
          )}
        </div>
      </div>
      {tall && (
        <button type="button" className="link outputs-toggle" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show less" : "Show all"}
        </button>
      )}
    </div>
  );
});
