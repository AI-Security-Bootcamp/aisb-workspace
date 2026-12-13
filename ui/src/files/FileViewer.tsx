import { serverUrl } from "../connection";
import type { FileRequest } from "../context";
import { CodeViewer } from "../editor/CodeViewer";
import type { LoadedFile } from "./useFile";

interface FileViewerProps {
  request: FileRequest;
  file: LoadedFile;
}

/** A read-only view of a file next to the lab (utilities, tests), beside the notebook. */
export function FileViewer({ request, file }: FileViewerProps) {
  if (file.status === "loading") return <p className="side-panel-message">Loading…</p>;
  if (file.status === "error") {
    return (
      <div className="side-panel-message">
        <p className="file-error">{file.message}</p>
        <p>
          <a href={serverUrl(`files/${request.path}`).href} target="_blank" rel="noopener noreferrer">
            Try opening it in a new tab
          </a>
        </p>
      </div>
    );
  }
  const { name, text } = file.content;
  return (
    <CodeViewer
      text={text}
      language={/\.pyi?$/.test(name) ? "python" : "plain"}
      line={request.line}
      endLine={request.endLine}
      label={`Contents of ${name} (read-only)`}
    />
  );
}
