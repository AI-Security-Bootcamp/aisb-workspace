import { memo, useEffect, useRef, useState } from "react";
import type { OutputItem } from "../store";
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
}

/** Everything a cell printed or displayed, in order. */
export const OutputArea = memo(function OutputArea({ outputs, running }: OutputAreaProps) {
  const [expanded, setExpanded] = useState(false);
  const [tall, setTall] = useState(false);
  const scroller = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const isRunning = useRef(running);
  isRunning.current = running;

  // Each new run follows its output again, even if the last one was scrolled away from.
  useEffect(() => {
    if (running) following.current = true;
  }, [running]);

  const hasOutput = outputs.length > 0;
  useEffect(() => {
    if (!hasOutput) return;
    // Outputs draw themselves asynchronously (images load, renderers arrive), so watch the size.
    const observer = new ResizeObserver(() => {
      setTall(content.current!.offsetHeight > TALL_OUTPUT);
      const area = scroller.current!;
      if (isRunning.current && following.current) area.scrollTop = area.scrollHeight;
    });
    observer.observe(content.current!);
    return () => observer.disconnect();
  }, [hasOutput]);

  if (!hasOutput) return null;

  const stopFollowingIfScrolledUp = () => {
    const area = scroller.current!;
    following.current = area.scrollTop + area.clientHeight >= area.scrollHeight - 8;
  };

  return (
    <div className="outputs">
      <div
        ref={scroller}
        className={tall && !expanded ? "outputs-scroll collapsed" : "outputs-scroll"}
        onScroll={stopFollowingIfScrolledUp}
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
