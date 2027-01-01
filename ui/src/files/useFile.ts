import { useEffect, useState } from "react";
import { type FileRequest, useWorkspace } from "../context";
import type { FileContent } from "../protocol";

export type LoadedFile =
  { status: "loading" } | { status: "ready"; content: FileContent } | { status: "error"; message: string };

/** How often a file on screen is read again, to follow changes to it (finished in the terminal, say). */
export const REREAD_MS = 2000;

/** The content of the file a request asks for, read from the server when asked for and again while shown. */
export function useFile(request: FileRequest | null): LoadedFile {
  const workspace = useWorkspace();
  const [loaded, setLoaded] = useState<{ path: string; file: LoadedFile } | null>(null);

  // Keyed on the request, not its path: opening a file again reads it again at once.
  useEffect(() => {
    if (request === null) return;
    let current = true;
    const path = request.path;
    const read = () =>
      workspace.readFile(path).then(
        // Unchanged content keeps the state as it is, so nothing is drawn again.
        (content) => current && setLoaded((last) => (sameFile(last, path, content) ? last : ready(path, content))),
        (error: Error) => current && setLoaded({ path, file: { status: "error", message: error.message } }),
      );
    void read();
    // Only while the page is in view: a hidden tab has nobody to show a change to.
    const timer = window.setInterval(() => document.visibilityState === "visible" && void read(), REREAD_MS);
    return () => {
      current = false;
      window.clearInterval(timer);
    };
  }, [request, workspace]);

  // What was loaded last may still be the file asked for before this one.
  return loaded !== null && loaded.path === request?.path ? loaded.file : { status: "loading" };
}

function ready(path: string, content: FileContent) {
  return { path, file: { status: "ready" as const, content } };
}

function sameFile(last: { path: string; file: LoadedFile } | null, path: string, content: FileContent): boolean {
  return last?.path === path && last.file.status === "ready" && last.file.content.text === content.text;
}
