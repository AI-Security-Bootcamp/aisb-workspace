import type { ErrorOutput as ErrorOutputData } from "../protocol";
import { AnsiText } from "./AnsiText";

// eslint-disable-next-line no-control-regex
const stripAnsi = (text: string) => text.replace(/\x1b\[[0-9;]*m/g, "");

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
