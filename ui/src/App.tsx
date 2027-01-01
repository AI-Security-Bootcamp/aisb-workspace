// The page: the top bar, the notebook, and beside it the side panel that the
// assistant's chat and the file viewer share.

import { lazy, Suspense, type SyntheticEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChatActions } from "./assistant/ChatActions";
import { ChatPanel } from "./assistant/ChatPanel";
import { Notebook } from "./components/Notebook";
import {
  ConnectionRefused,
  KernelFailure,
  NoticeToast,
  OutdatedBanner,
  ReconnectingBanner,
  SaveFailure,
} from "./components/Notices";
import { TopBar } from "./components/TopBar";
import {
  type AskAssistant,
  AskAssistantContext,
  type FileRequest,
  OpenFileContext,
  OpenViewContext,
  RevealCellContext,
  type RunInTerminal,
  RunInTerminalContext,
  useWorkspace,
  useWorkspaceState,
} from "./context";
import { FileViewer } from "./files/FileViewer";
import { instanceText } from "./labs/InstanceLabel";
import { LabPicker } from "./labs/LabPicker";
import { LabUpdated } from "./labs/LabUpdated";
import { NameDialog, wasAskedForName } from "./people/NameDialog";
import { useFile } from "./files/useFile";
import { isOutdated } from "./outdated";
import { Icon } from "./ui/Icon";
import { SidePanel, type SidePanelTab } from "./ui/SidePanel";
import { useStoredFlag } from "./ui/useStoredFlag";
import { isAssistantShortcut } from "./ui/keys";
import { viewAddress } from "./views/address";
import { useReloads, ViewActions, ViewPanel } from "./views/ViewPanel";

type PanelId = "assistant" | "file" | "view";

// xterm.js is large and only needed once the terminal is opened.
const TerminalPanel = lazy(() => import("./terminal/TerminalPanel"));

/** Below this width the side panel lies over the notebook (see layout.css), so it starts closed. */
const ROOM_FOR_SIDE_PANEL = 1100;

export function App() {
  const workspace = useWorkspace();
  const state = useWorkspaceState();

  // ---- the side panel: the assistant's chat, a file and a page it made, as tabs when several are open ----
  const [chatOpen, setChatOpen] = useStoredFlag(
    "aisb-workspace.assistant-open",
    () => window.innerWidth > ROOM_FOR_SIDE_PANEL,
  );
  const [fileRequest, setFileRequest] = useState<FileRequest | null>(null);
  const [front, setFront] = useState<PanelId>("assistant");
  const file = useFile(fileRequest);

  const openFile = useCallback((request: FileRequest) => {
    setFileRequest(request);
    setFront("file");
  }, []);
  const [viewName, setViewName] = useState<string | null>(null);
  const [reloads, reloadView] = useReloads(viewName);
  const openView = useCallback((name: string) => {
    setViewName(name);
    setFront("view");
  }, []);
  const showChat = useCallback(() => {
    setChatOpen(true);
    setFront("assistant");
  }, [setChatOpen]);
  const closeChat = useCallback(() => {
    setChatOpen(false);
    setFront("file");
  }, [setChatOpen]);
  const chatInFront = chatOpen && front === "assistant";
  // With something else in front, this brings the chat forward rather than closing it.
  const toggleChat = chatInFront ? closeChat : showChat;

  // ---- the terminal at the bottom of the page ----
  const [terminalOpen, setTerminalOpen] = useStoredFlag("aisb-workspace.terminal-open", () => false);
  // Counts Runs and Pastes: the panel reconnects on one if its session ended or its connection dropped,
  // so what runs is never out of sight.
  const [terminalUses, setTerminalUses] = useState(0);
  const runInTerminal = useCallback<RunInTerminal>(
    (code, execute) => {
      setTerminalOpen(true);
      setTerminalUses((count) => count + 1);
      void workspace.runInTerminal(code, execute);
    },
    [setTerminalOpen, workspace],
  );
  useEffect(() => {
    // Ctrl+` opens and closes it, as in VS Code (on a Mac too).
    const onKeyDown = (event: KeyboardEvent) => {
      if (!event.ctrlKey || event.key !== "`") return;
      event.preventDefault();
      setTerminalOpen(!terminalOpen);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [terminalOpen, setTerminalOpen]);

  // ---- which cell the participant is working in: what a message to the assistant is about ----
  const [focusedCell, setFocusedCell] = useState<string | null>(null);
  const noteCell = (event: SyntheticEvent) => {
    const id = (event.target as Element).closest?.("[data-cell-id]")?.getAttribute("data-cell-id");
    if (id) setFocusedCell(id);
  };
  const focusedCellStillThere = state.cells.some((cell) => cell.id === focusedCell) ? focusedCell : null;

  // ---- the others in this Workspace see which cell this tab is in, and by what name ----
  useEffect(() => {
    if (state.connection === "open" && state.labOpen) workspace.setFocus(focusedCellStillThere);
  }, [workspace, focusedCellStillThere, state.connection, state.labOpen]);
  const someoneElseIsHere = state.people.some((person) => person.tab !== state.tab);
  const [askingName, setAskingName] = useState(false);
  useEffect(() => {
    if (someoneElseIsHere && !workspace.savedName() && !wasAskedForName()) setAskingName(true);
  }, [someoneElseIsHere, workspace]);

  // ---- going to a cell from elsewhere on the page (a chip in the chat, "to review") ----
  const [revealed, setRevealed] = useState({ id: "", count: 0 });
  const revealCell = useCallback((id: string) => {
    scrollToCell(id);
    setRevealed((last) => ({ id, count: last.count + 1 }));
  }, []);

  // ---- asking the assistant about a cell ----
  const [composerFocus, setComposerFocus] = useState(0);
  const hasAssistant = state.assistant !== null;
  const ask = useMemo<AskAssistant | null>(() => {
    if (!hasAssistant) return null;
    return (cellId, question) => {
      setFocusedCell(cellId);
      showChat();
      if (question) void workspace.chat(question, cellId);
      else setComposerFocus((count) => count + 1);
    };
  }, [hasAssistant, showChat, workspace]);

  // The shortcut for the assistant also moves the cursor: into the chat, and from there back to where it was.
  const focusBeforeChat = useRef<HTMLElement | null>(null);
  useEffect(() => {
    if (!hasAssistant) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isAssistantShortcut(event)) return;
      event.preventDefault();
      toggleChat();
      if (chatInFront) {
        if (document.activeElement?.closest(".side-panel")) focusBeforeChat.current?.focus();
      } else {
        focusBeforeChat.current = document.activeElement as HTMLElement | null;
        setComposerFocus((count) => count + 1);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [hasAssistant, chatInFront, toggleChat]);

  useEffect(() => {
    // The checkout and the instance too: tabs of two Workspaces are told apart in the tab bar.
    const where = state.instance ? ` · ${instanceText(state.instance)}` : "";
    document.title = state.title ? `${state.title}${where} · AISB Workspace` : `AISB Workspace${where}`;
  }, [state.title, state.instance]);

  // A file or page opened from the last lab belongs to that lab.
  useEffect(() => {
    setFileRequest(null);
    setViewName(null);
    setFocusedCell(null);
  }, [state.path]);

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

  if (state.connection === "denied") return <ConnectionRefused />;
  if (!state.loaded) {
    return (
      <main className="standalone-message">
        <p>
          <span className="spinner" aria-hidden="true" /> Connecting to Workspace…
        </p>
      </main>
    );
  }

  const outdated = isOutdated(state.instance?.interface);
  if (!state.labOpen) {
    return (
      <>
        {outdated && <OutdatedBanner />}
        <LabPicker instance={state.instance} />
        <NoticeToast state={state} />
      </>
    );
  }

  const tabs: SidePanelTab[] = [];
  if (state.assistant !== null && chatOpen) {
    tabs.push({
      id: "assistant",
      title: (
        <span className="assistant-title">
          <Icon name="sparkle" size={14} /> Assistant
        </span>
      ),
      actions: <ChatActions assistant={state.assistant} />,
      content: (
        <ChatPanel
          assistant={state.assistant}
          connected={state.connection === "open"}
          focusedCell={focusedCellStillThere}
          onClearFocusedCell={() => setFocusedCell(null)}
          focusRequest={composerFocus}
        />
      ),
      onClose: closeChat,
    });
  }
  if (fileRequest !== null) {
    const name = file.status === "ready" ? file.content.name : fileRequest.path;
    tabs.push({
      id: "file",
      // In a tab there is room for the file's name only; alone, for where it lives too.
      title: <span className="file-title">{tabs.length > 0 ? name.split("/").at(-1) : name}</span>,
      tooltip: name,
      content: <FileViewer request={fileRequest} file={file} />,
      onClose: () => {
        setFileRequest(null);
        setFront("assistant");
      },
    });
  }

  const view = state.views.find((each) => each.name === viewName);
  if (view !== undefined) {
    const address = viewAddress(view, state);
    const askToRestart = () => {
      showChat();
      void workspace.chat(`The server for “${view.title}” (${view.name}) is not running. Please start it again.`, null);
    };
    tabs.push({
      id: "view",
      title: view.title,
      tooltip: view.title,
      actions: <ViewActions address={address} onReload={reloadView} />,
      content: (
        <ViewPanel
          view={view}
          address={address}
          reloads={reloads}
          assistantBusy={state.assistant?.running ?? false}
          onRestart={hasAssistant ? askToRestart : null}
        />
      ),
      onClose: () => {
        setViewName(null);
        setFront("assistant");
      },
    });
  }

  return (
    <OpenFileContext.Provider value={openFile}>
      <OpenViewContext.Provider value={openView}>
        <RunInTerminalContext.Provider value={runInTerminal}>
          <RevealCellContext.Provider value={revealCell}>
            <AskAssistantContext.Provider value={ask}>
              <TopBar
                state={state}
                chatOpen={chatInFront}
                onToggleChat={toggleChat}
                terminalOpen={terminalOpen}
                onToggleTerminal={() => setTerminalOpen(!terminalOpen)}
              />
              {state.connection !== "open" && <ReconnectingBanner />}
              {outdated && <OutdatedBanner />}
              {state.saveProblem && <SaveFailure message={state.saveProblem} />}
              {state.kernel.status === "failed" && <KernelFailure kernel={state.kernel} />}
              {state.labUpdate && (
                <LabUpdated
                  update={state.labUpdate}
                  onAskAssistant={hasAssistant ? showChat : null}
                  assistantRunning={state.assistant?.running ?? false}
                />
              )}
              <div className="workspace">
                <main className="notebook-scroll" onFocusCapture={noteCell} onPointerDownCapture={noteCell}>
                  {/* Keyed by the lab, so that editors and other local state start afresh in another lab. */}
                  <Notebook key={state.path} state={state} highlight={revealed} />
                </main>
                {/* A file or a page needs room; the chat is content with less. */}
                <SidePanel
                  tabs={tabs}
                  front={front}
                  onBringToFront={(id) => setFront(id as PanelId)}
                  wide={fileRequest !== null || view !== undefined}
                />
              </div>
              {terminalOpen && (
                <Suspense fallback={null}>
                  <TerminalPanel
                    forwards={state.ports}
                    uses={terminalUses}
                    labEnvironment={state.labOpen ? state.environment : null}
                    connection={state.connection}
                    relayWorks={state.relayedAddressesWork}
                    onClose={() => setTerminalOpen(false)}
                  />
                </Suspense>
              )}
              <NoticeToast state={state} />
              {askingName && <NameDialog onClose={() => setAskingName(false)} />}
            </AskAssistantContext.Provider>
          </RevealCellContext.Provider>
        </RunInTerminalContext.Provider>
      </OpenViewContext.Provider>
    </OpenFileContext.Provider>
  );
}

/** Bring a cell into view, unless its top is in view already. */
function scrollToCell(id: string): void {
  const cell = document.querySelector(`[data-cell-id="${CSS.escape(id)}"]`);
  const scroller = cell?.closest(".notebook-scroll");
  if (!cell || !scroller) return;
  const { top } = cell.getBoundingClientRect();
  const view = scroller.getBoundingClientRect();
  // The top is where a cell says what it is (and where a review bar sits), so that is what to show.
  if (top < view.top || top > view.bottom - 80) cell.scrollIntoView({ behavior: "smooth", block: "start" });
}
