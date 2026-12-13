import { useEffect, useState } from "react";
import { serverUrl } from "../connection";
import { type FileRequest, useWorkspace } from "../context";
import { CodeViewer } from "../editor/CodeViewer";
import type { FileContent } from "../protocol";
import { SidePanel } from "../ui/SidePanel";

type Loaded = { path: string; content: FileContent } | { path: string; error: string };

interface FileViewerProps {
  request: FileRequest;
  onClose(): void;
}

/** A read-only view of a file next to the lab (utilities, tests), beside the notebook. */
export function FileViewer({ request, onClose }: FileViewerProps) {
  const workspace = useWorkspace();
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  // Read the file each time it is asked for: it may have changed on disk.
  useEffect(() => {
    let current = true;
    workspace.readFile(request.path).then(
      (content) => current && setLoaded({ path: request.path, content }),
      (error: Error) => current && setLoaded({ path: request.path, error: error.message }),
    );
    return () => {
      current = false;
    };
  }, [request, workspace]);

  // What is on screen may still be the file asked for before this one.
  const shown = loaded?.path === request.path ? loaded : null;
  const name = shown && "content" in shown ? shown.content.name : request.path;

  return (
    <SidePanel title={name} label="File viewer" onClose={onClose}>
      {shown === null ? (
        <p className="side-panel-message">Loading…</p>
      ) : "error" in shown ? (
        <div className="side-panel-message">
          <p className="file-error">{shown.error}</p>
          <p>
            <a href={serverUrl(`files/${request.path}`).href} target="_blank" rel="noopener noreferrer">
              Try opening it in a new tab
            </a>
          </p>
        </div>
      ) : (
        <CodeViewer
          text={shown.content.text}
          language={/\.pyi?$/.test(shown.content.name) ? "python" : "plain"}
          line={request.line}
          endLine={request.endLine}
          label={`Contents of ${name} (read-only)`}
        />
      )}
    </SidePanel>
  );
}
