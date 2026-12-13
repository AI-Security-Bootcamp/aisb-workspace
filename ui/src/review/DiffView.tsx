import { useMemo } from "react";
import { diffLines } from "./diff";

const SIGNS = { context: " ", added: "+", removed: "−" };

/** What changed between two versions of a cell's source: removed and added lines, a few unchanged ones around them. */
export function DiffView({ before, after }: { before: string; after: string }) {
  const hunks = useMemo(() => diffLines(before, after), [before, after]);
  return (
    <div className="diff" role="group" aria-label="The assistant's changes">
      {hunks.map((hunk, hunkIndex) => (
        <div key={hunkIndex}>
          {hunkIndex > 0 && <div className="diff-gap">⋯</div>}
          {hunk.map((line, lineIndex) => (
            <div key={lineIndex} className={`diff-line ${line.kind}`}>
              <span className="diff-sign">{SIGNS[line.kind]}</span>
              <span className="diff-text">
                {line.segments.map((segment, index) =>
                  segment.changed ? <mark key={index}>{segment.text}</mark> : segment.text,
                )}
              </span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
