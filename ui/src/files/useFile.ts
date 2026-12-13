import { useEffect, useState } from "react";
import { type FileRequest, useWorkspace } from "../context";
import type { FileContent } from "../protocol";

export type LoadedFile =
  { status: "loading" } | { status: "ready"; content: FileContent } | { status: "error"; message: string };

/** The content of the file a request asks for, read from the server each time it is asked for. */
export function useFile(request: FileRequest | null): LoadedFile {
  const workspace = useWorkspace();
  const [loaded, setLoaded] = useState<{ path: string; file: LoadedFile } | null>(null);

  // Keyed on the request, not its path: opening a file again reads it again, as it may have changed on disk.
  useEffect(() => {
    if (request === null) return;
    let current = true;
    const path = request.path;
    workspace.readFile(path).then(
      (content) => current && setLoaded({ path, file: { status: "ready", content } }),
      (error: Error) => current && setLoaded({ path, file: { status: "error", message: error.message } }),
    );
    return () => {
      current = false;
    };
  }, [request, workspace]);

  // What was loaded last may still be the file asked for before this one.
  return loaded !== null && loaded.path === request?.path ? loaded.file : { status: "loading" };
}
