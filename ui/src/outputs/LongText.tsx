import { type ReactNode, useEffect, useState } from "react";
import { useFollowBottom } from "../ui/useFollowBottom";

/**
 * A text output taller than this (in pixels, about 36 lines) is cut to an area
 * of about 30 lines that scrolls (see `.long-text.clamped`). The gap between
 * the two means a text only a few lines over the limit is left alone.
 */
const LONG_TEXT = 675;

interface LongTextProps {
  /** How many lines the text has, to say what "Show all" will show. */
  lines: number;
  /** While the cell runs, the newest lines stay in view, as in a terminal. */
  running: boolean;
  /** The drawn text output. */
  children: ReactNode;
}

/**
 * One text output (something printed, a long `repr`), cut short when it is
 * long: a training log of a thousand lines should not push the rest of the lab
 * off the page. "Show all" brings back the whole text.
 */
export function LongText({ lines, running, children }: LongTextProps) {
  const [expanded, setExpanded] = useState(false);
  const [long, setLong] = useState(false);

  const { scroller, content, onScroll, follow } = useFollowBottom<HTMLDivElement, HTMLDivElement>({
    enabled: running,
    // The text is drawn asynchronously and grows while the cell runs, so its height is watched.
    onResize: (element) => setLong(element.offsetHeight > LONG_TEXT),
  });

  // Each new run follows its output again, even if the last one was scrolled away from.
  useEffect(() => {
    if (running) follow();
  }, [running, follow]);

  return (
    <>
      <div ref={scroller} className={long && !expanded ? "long-text clamped" : "long-text"} onScroll={onScroll}>
        <div ref={content}>{children}</div>
      </div>
      {long && (
        <button type="button" className="link outputs-toggle" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show less" : `Show all ${lines.toLocaleString("en")} lines`}
        </button>
      )}
    </>
  );
}
