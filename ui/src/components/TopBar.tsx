import { useState } from "react";
import { AssistantButton } from "../assistant/AssistantButton";
import { useWorkspace } from "../context";
import { FilesMenu } from "../files/FilesMenu";
import { LabsMenu } from "../labs/LabsMenu";
import { OutlineMenu } from "../outline/OutlineMenu";
import type { KernelStatus } from "../protocol";
import { People } from "../people/People";
import { PortsMenu } from "../ports/PortsMenu";
import { ReviewSummary } from "../review/ReviewSummary";
import { hasUnsavedChanges, isRunning, type WorkspaceState } from "../store";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { InstanceLabel } from "../labs/InstanceLabel";
import { ThemeButton } from "./ThemeButton";
import { shortcut } from "../ui/keys";

// "Python" rather than "kernel": the word a participant new to notebooks already knows.
const KERNEL_LABELS: Record<KernelStatus, string> = {
  starting: "Python starting…",
  idle: "Python ready",
  busy: "Python running",
  restarting: "Python restarting…",
  failed: "Python failed",
};

interface TopBarProps {
  state: WorkspaceState;
  /** The assistant's chat is showing beside the notebook. */
  chatOpen: boolean;
  onToggleChat(): void;
  terminalOpen: boolean;
  onToggleTerminal(): void;
}

/** The bar across the top: what lab this is, whether it is saved, and the lab-wide actions. */
export function TopBar({ state, chatOpen, onToggleChat, terminalOpen, onToggleTerminal }: TopBarProps) {
  const workspace = useWorkspace();
  const [confirmingRestart, setConfirmingRestart] = useState(false);
  const connected = state.connection === "open";
  const canRun = connected && state.kernel.status !== "failed";

  return (
    <header className="topbar">
      <h1 className="title">
        <LabsMenu title={state.title} path={state.path} />
      </h1>
      <InstanceLabel label={state.instance} />
      {state.authoring && (
        <span
          className="authoring"
          title="Workspace was started with --authoring: instruction cells can be edited too."
        >
          Authoring
        </span>
      )}
      <SavedState state={state} />
      <IconButton
        icon="undo"
        label={`Undo the last change to the lab (${shortcut("Z")})`}
        disabled={!state.canUndo || !connected}
        onClick={() => workspace.undo()}
      />
      <IconButton
        icon="redo"
        label={`Redo (${shortcut("Shift+Z")})`}
        disabled={!state.canRedo || !connected}
        onClick={() => workspace.redo()}
      />

      <span className="spacer" />

      <People people={state.people} tab={state.tab} />
      <ReviewSummary cells={state.cells} />
      {/* Without a connection the last known state would be a guess. */}
      <span
        className={connected ? `kernel ${state.kernel.status}` : "kernel disconnected"}
        title="The Python process (the “kernel”) that runs this lab's code and keeps its variables."
      >
        <span className="dot" /> {connected ? KERNEL_LABELS[state.kernel.status] : "Not connected"}
      </span>
      {isRunning(state) ? (
        <button
          type="button"
          className="button"
          title="Stop what is running"
          disabled={!connected}
          onClick={() => workspace.interrupt()}
        >
          <Icon name="stop" size={13} /> <span className="button-label">Interrupt</span>
        </button>
      ) : (
        <button
          type="button"
          className="button"
          title="Run every code cell, from top to bottom"
          disabled={!canRun}
          onClick={() => workspace.runAll()}
        >
          <Icon name="playAll" size={13} /> <span className="button-label">Run all</span>
        </button>
      )}
      <button
        type="button"
        className="button"
        title="Restart Python: clears all variables and outputs"
        disabled={!connected}
        onClick={() => setConfirmingRestart(true)}
      >
        <Icon name="restart" size={14} /> <span className="button-label">Restart</span>
      </button>
      <OutlineMenu cells={state.cells} />
      <FilesMenu files={state.files} views={state.views.filter((view) => view.kind === "files")} />
      <button
        type="button"
        className={terminalOpen ? "button active" : "button"}
        title="A terminal on this machine, in the repository's folder (Ctrl+`)"
        aria-pressed={terminalOpen}
        onClick={onToggleTerminal}
      >
        <Icon name="terminal" size={14} /> <span className="button-label">Terminal</span>
      </button>
      {state.ports !== null && (
        <PortsMenu
          forwards={state.ports}
          relayWorks={state.relayedAddressesWork}
          lab={state.path}
          views={state.views}
        />
      )}
      {state.assistant && <AssistantButton open={chatOpen} running={state.assistant.running} onToggle={onToggleChat} />}
      <ThemeButton />

      {confirmingRestart && (
        <ConfirmDialog
          title="Restart Python?"
          confirmLabel="Restart"
          onCancel={() => setConfirmingRestart(false)}
          onConfirm={() => {
            setConfirmingRestart(false);
            workspace.restart();
          }}
        >
          <p>
            Anything that is running stops, and all variables and outputs are cleared. Your code and notes are kept; run
            the cells again to get the outputs back.
          </p>
        </ConfirmDialog>
      )}
    </header>
  );
}

function SavedState({ state }: { state: WorkspaceState }) {
  // While saving fails, nothing typed reaches the file, whatever the file last held.
  if (state.saveProblem) {
    return (
      <span className="saved problem" title={state.saveProblem}>
        Not saved
      </span>
    );
  }
  const unsaved = hasUnsavedChanges(state);
  const file = state.path.split("/").at(-1);
  const label = !unsaved ? "Saved" : state.connection === "open" ? "Saving…" : "Not saved";
  return (
    <span className="saved" title={`Your work is saved automatically to ${state.path}`}>
      {label} <span className="saved-file">{file}</span>
    </span>
  );
}
