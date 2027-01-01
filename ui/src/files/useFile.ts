import { useEffect, useState } from "react";
import { type FileRequest, useWorkspace } from "../context";
import type { FileContent, FileUnchanged } from "../protocol";

export type LoadedFile =
  { status: "loading" } | { status: "ready"; content: FileContent } | { status: "error"; message: string };

/** How often a file on screen is read again, to follow changes to it (finished in the terminal, say). */
export const REREAD_MS = 2000;

type ReadFile = (path: string, ifChanged?: string) => Promise<FileContent | FileUnchanged>;

/** The content of the file a request asks for, read from the server when asked for and again while shown. */
export function useFile(request: FileRequest | null): LoadedFile {
  const workspace = useWorkspace();
  const [loaded, setLoaded] = useState<{ path: string; file: LoadedFile } | null>(null);

  // Keyed on the request, not its path: opening a file again reads it again at once, in full.
  useEffect(() => {
    if (request === null) return;
    const path = request.path;
    return followFile(
      (file, ifChanged) => workspace.readFile(file, ifChanged),
      path,
      (file) => setLoaded({ path, file }),
    );
  }, [request, workspace]);

  // What was loaded last may still be the file asked for before this one.
  return loaded !== null && loaded.path === request?.path ? loaded.file : { status: "loading" };
}

/**
 * Read the file now, and again every REREAD_MS while the page is in view (a hidden tab has nobody
 * to show a change to). Later reads send the stamp of the copy shown, so an unchanged file comes
 * back as `unchanged`, not in full. Returns the function that stops following it.
 */
export function followFile(
  readFile: ReadFile,
  path: string,
  show: (file: LoadedFile) => void,
  visible: () => boolean = () => document.visibilityState === "visible",
): () => void {
  let stopped = false;
  // The stamp of the copy shown; none after an error, so the file is read in full once it is back.
  let stamp: string | undefined;
  const read = () =>
    readFile(path, stamp).then(
      (reply) => {
        if (stopped || "unchanged" in reply) return;
        stamp = reply.stamp;
        show({ status: "ready", content: reply });
      },
      (error: Error) => {
        if (stopped) return;
        stamp = undefined;
        show({ status: "error", message: error.message });
      },
    );
  void read();
  const timer = setInterval(() => visible() && void read(), REREAD_MS);
  return () => {
    stopped = true;
    clearInterval(timer);
  };
}
