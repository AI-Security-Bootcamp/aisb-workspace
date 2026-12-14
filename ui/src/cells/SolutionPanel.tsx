import { useEffect, useMemo, useRef, useState } from "react";
import { HINT_NOT_SOLUTION } from "../assistant/suggestions";
import { useAskAssistant, useWorkspace } from "../context";
import { escapeHtml, highlightPython } from "../editor/highlight";
import type { CellState } from "../store";

interface SolutionPanelProps {
  cell: CellState;
  onClose(): void;
}

/**
 * The reference solution of an exercise, opened from the cell's "more" menu.
 * It asks before showing anything: working out the answer is the exercise, and
 * a solution that is one click away is hard not to read.
 *
 * It opens below the cell's code, which in a long cell is off screen: it scrolls
 * into view and flashes when it opens, and again when the solution appears.
 */
export function SolutionPanel({ cell, onClose }: SolutionPanelProps) {
  const workspace = useWorkspace();
  const ask = useAskAssistant();
  // undefined: not asked for yet; null: the server has none.
  const [solution, setSolution] = useState<string | null | undefined>(undefined);
  const panel = useRef<HTMLElement>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    const element = panel.current;
    if (!element) return;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    element.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "nearest" });
    // Focus goes to the panel, not to "Show solution": Enter should not reveal the answer by accident.
    element.focus({ preventScroll: true });
  }, [solution]);
  // When the answer is a file of text (a prompt, say), it is not Python to highlight.
  const isCode = typeof cell.options.solution !== "string";
  const html = useMemo(
    () => (typeof solution === "string" ? (isCode ? highlightPython(solution) : escapeHtml(solution)) : ""),
    [solution, isCode],
  );

  if (solution === undefined) {
    return (
      <section key="ask" ref={panel} className="solution" aria-label="Reference solution" tabIndex={-1}>
        <div className="solution-confirm">
          <span>Have you tried it yourself? You learn the most from an exercise before you read its answer.</span>
          <span className="spacer" />
          {ask && (
            <button
              type="button"
              className="link assistant"
              onClick={() => {
                ask(cell.id, HINT_NOT_SOLUTION);
                onClose();
              }}
            >
              Ask for a hint instead
            </button>
          )}
          <button
            type="button"
            className="button"
            onClick={async () => setSolution(await workspace.getSolution(cell.id))}
          >
            Show solution
          </button>
          <button type="button" className="link" onClick={onClose}>
            Close
          </button>
        </div>
      </section>
    );
  }

  return (
    <section key="shown" ref={panel} className="solution" aria-label="Reference solution" tabIndex={-1}>
      <div className="solution-bar">
        <span className="solution-label">Reference solution</span>
        <span className="spacer" />
        {solution !== null && (
          <>
            <button
              type="button"
              className="link"
              title="Copy the reference solution, to put it where you want it"
              onClick={async () => {
                await navigator.clipboard.writeText(solution);
                setCopied(true);
                window.setTimeout(() => setCopied(false), 2000);
              }}
            >
              {copied ? "Copied" : "Copy"}
            </button>
            <button
              type="button"
              className="link"
              title={
                isCode
                  ? `Replace your \`${cell.options.exercise}\` in this cell with the reference solution; the rest of the cell stays. You can undo this.`
                  : "Put the reference answer in this cell's text field. You can undo this."
              }
              onClick={async () => {
                // The cell now shows the solution; no need to show it twice. If the cell has nothing
                // for it to replace, the server says so and the panel stays open, to copy from.
                if (await workspace.applySolution(cell.id)) onClose();
              }}
            >
              {isCode ? `Replace ${cell.options.exercise ?? "it"} in cell` : "Put in cell"}
            </button>
          </>
        )}
        <button type="button" className="link" onClick={onClose}>
          Close
        </button>
      </div>
      {solution === null ? (
        <p className="solution-missing">The reference solution for this exercise could not be found.</p>
      ) : (
        <pre className={isCode ? "code-block" : "code-block prose-text"}>
          <code dangerouslySetInnerHTML={{ __html: html }} />
        </pre>
      )}
    </section>
  );
}
