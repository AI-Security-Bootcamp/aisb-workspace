// What components reach without it being passed down through every level:
// the lab itself, and the way to open a file beside the notebook.

import { createContext, useContext, useSyncExternalStore } from "react";
import type { WorkspaceState } from "./store";
import type { Workspace } from "./workspace";

export const WorkspaceContext = createContext<Workspace | null>(null);

/** The lab: call its methods to edit, run and so on. The object never changes. */
export function useWorkspace(): Workspace {
  const workspace = useContext(WorkspaceContext);
  if (workspace === null) throw new Error("No Workspace is provided.");
  return workspace;
}

/** The lab's current state; the component redraws when it changes. */
export function useWorkspaceState(): WorkspaceState {
  const workspace = useWorkspace();
  return useSyncExternalStore(workspace.subscribe, workspace.getState);
}

/** A file to show in the viewer, optionally at a range of lines (counted from 1). */
export interface FileRequest {
  path: string;
  line: number | null;
  endLine: number | null;
}

export const OpenFileContext = createContext<(request: FileRequest) => void>(() => undefined);

/** Opens a file in the viewer beside the notebook. */
export function useOpenFile(): (request: FileRequest) => void {
  return useContext(OpenFileContext);
}
