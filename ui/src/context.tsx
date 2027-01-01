// What components reach without it being passed down through every level:
// the lab itself, and the page-wide actions: open a file beside the notebook,
// go to a cell, ask the assistant about a cell.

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

export const OpenViewContext = createContext<(name: string) => void>(() => undefined);

/** Opens a view, a page the assistant made, beside the notebook. */
export function useOpenView(): (name: string) => void {
  return useContext(OpenViewContext);
}

export const RevealCellContext = createContext<(cellId: string) => void>(() => undefined);

/** Scrolls a cell into view and highlights it for a moment. */
export function useRevealCell(): (cellId: string) => void {
  return useContext(RevealCellContext);
}

/**
 * Opens the assistant about a cell. With a `question` it is sent at once;
 * without one the participant is left to type their own.
 */
export type AskAssistant = (cellId: string, question?: string) => void;

export const AskAssistantContext = createContext<AskAssistant | null>(null);

/** How to ask the assistant about a cell; null when Workspace runs without an assistant. */
export function useAskAssistant(): AskAssistant | null {
  return useContext(AskAssistantContext);
}

/** Puts code into the terminal (and runs it, with `execute`), opening the terminal if need be. */
export type RunInTerminal = (code: string, execute: boolean) => void;

export const RunInTerminalContext = createContext<RunInTerminal | null>(null);

/** Null where there is no terminal to run code in. */
export function useRunInTerminal(): RunInTerminal | null {
  return useContext(RunInTerminalContext);
}
