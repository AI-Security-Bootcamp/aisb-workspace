// The page: the top bar, the notebook, and beside it the file viewer.

import { useEffect, useState } from "react";
import { Notebook } from "./components/Notebook";
import { AccessNeeded, KernelFailure, NoticeToast, ReconnectingBanner } from "./components/Notices";
import { TopBar } from "./components/TopBar";
import { type FileRequest, OpenFileContext, useWorkspace, useWorkspaceState } from "./context";
import { FileViewer } from "./files/FileViewer";

export function App() {
  const workspace = useWorkspace();
  const state = useWorkspaceState();
  const [openFile, setOpenFile] = useState<FileRequest | null>(null);

  useEffect(() => {
    if (state.title) document.title = `${state.title} · AISB Workspace`;
  }, [state.title]);

  // Ctrl/Cmd+Z undoes the last change to the lab. Inside an editor or a text
  // field the keys keep their usual meaning: undo typing there.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "z") return;
      if ((event.target as Element).closest(".cm-editor, textarea, input, select")) return;
      event.preventDefault();
      if (event.shiftKey) workspace.redo();
      else workspace.undo();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [workspace]);

  if (state.connection === "denied") return <AccessNeeded />;
  if (!state.loaded) {
    return (
      <main className="standalone-message">
        <p>
          <span className="spinner" aria-hidden="true" /> Connecting to Workspace…
        </p>
      </main>
    );
  }

  return (
    <OpenFileContext.Provider value={setOpenFile}>
      <TopBar state={state} />
      {state.connection !== "open" && <ReconnectingBanner />}
      {state.kernel.status === "failed" && <KernelFailure kernel={state.kernel} />}
      <div className="workspace">
        <main className="notebook-scroll">
          <Notebook state={state} />
        </main>
        {/* The right-hand side: the file viewer today, other side panels later. */}
        {openFile && <FileViewer request={openFile} onClose={() => setOpenFile(null)} />}
      </div>
      <NoticeToast notice={state.notice} />
    </OpenFileContext.Provider>
  );
}
