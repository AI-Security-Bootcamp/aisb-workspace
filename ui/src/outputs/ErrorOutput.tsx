import { stripAnsi } from "../ansi";
import type { ErrorOutput as ErrorOutputData } from "../protocol";
import { AnsiText } from "./AnsiText";

/**
 * An exception raised by a cell. It leads with the one line that says what
 * went wrong; the traceback, often long, is one click away.
 */
export function ErrorOutput({ error }: { error: ErrorOutputData }) {
  const message = stripAnsi(error.evalue).trim();
  return (
    <div className="output output-error" role="alert">
      <div className="error-summary">
        <strong>{error.ename}</strong>
        {message && `: ${message}`}
      </div>
      {error.traceback.length > 0 && (
        <details>
          <summary>Traceback</summary>
          <AnsiText text={error.traceback.join("\n")} />
        </details>
      )}
    </div>
  );
}
