import { useEffect, useState } from "react";
import { useRevealCell, useWorkspace } from "../context";
import type { KernelState } from "../protocol";
import type { Notice, WorkspaceState } from "../store";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { portUrl } from "../ports/address";
import { ForwardByHand, NO_RELAY_REASON } from "../ports/ForwardByHand";

const NOTICE_LIFETIME_MS = 12_000;

/** A short message at the bottom of the page: "Cell deleted" with Undo, or why an action was refused. */
export function NoticeToast({ state }: { state: WorkspaceState }) {
  const workspace = useWorkspace();
  const { notice } = state;
  // A change someone else made, or one from outside Workspace, must not go unnoticed:
  // those notices stay until dismissed.
  const lasting =
    notice?.kind === "lab_reloaded" ||
    notice?.kind === "typing_replaced" ||
    notice?.kind === "typing_left_behind" ||
    (notice?.kind === "undone" && notice.by !== state.tab);

  useEffect(() => {
    if (notice === null || lasting) return;
    const timer = window.setTimeout(() => workspace.dismissNotice(), NOTICE_LIFETIME_MS);
    return () => window.clearTimeout(timer);
  }, [notice, lasting, workspace]);

  if (notice === null) return null;
  return (
    // Why something was refused must not be missed; "Cell deleted" is a mere confirmation.
    <div className={`toast ${notice.kind}`} role={notice.kind === "error" ? "alert" : "status"}>
      {notice.kind === "cell_deleted" ? (
        <>
          Cell deleted
          <button type="button" className="link" onClick={() => workspace.undo()}>
            <Icon name="undo" size={14} /> Undo
          </button>
        </>
      ) : notice.kind === "lab_reloaded" ? (
        <LabReloaded notice={notice} />
      ) : notice.kind === "undone" ? (
        <Undone notice={notice} state={state} />
      ) : notice.kind === "typing_replaced" ? (
        <TypingReplaced notice={notice} state={state} />
      ) : notice.kind === "typing_left_behind" ? (
        <TypingLeftBehind notice={notice} />
      ) : notice.kind === "port_forwarded" ? (
        <span className="toast-text">
          {notice.label ? <code>{notice.label}</code> : "A server"} is listening on port {notice.port}.
          {state.relayedAddressesWork ? (
            <a className="link" href={portUrl(notice.port)} target="_blank" rel="noopener noreferrer">
              Open <Icon name="external" size={12} />
            </a>
          ) : (
            <>
              {" "}
              {NO_RELAY_REASON} <ForwardByHand port={notice.port} />
            </>
          )}
        </span>
      ) : (
        notice.message
      )}
      <IconButton className="link" icon="x" label="Dismiss" size={13} onClick={() => workspace.dismissNotice()} />
    </div>
  );
}

/** "The lab file changed outside Workspace: 2 cells changed, 1 added", with a way to the cells and Undo. */
function LabReloaded({ notice }: { notice: Extract<Notice, { kind: "lab_reloaded" }> }) {
  const workspace = useWorkspace();
  const revealCell = useRevealCell();
  const parts = [
    count(notice.changed.length, "cell changed", "cells changed"),
    count(notice.added.length, "added", "added"),
    count(notice.removed, "removed", "removed"),
  ].filter(Boolean);
  const first = notice.changed[0] ?? notice.added[0];
  return (
    <span className="toast-text">
      The lab file changed outside Workspace: {parts.join(", ")}.
      {notice.conflicts.length > 0 &&
        ` ${count(notice.conflicts.length, "cell was", "cells were")} also being edited here: your version is kept on the cell to restore.`}
      {first !== undefined && (
        <button type="button" className="link" onClick={() => revealCell(first)}>
          Show
        </button>
      )}
      {notice.undoable && (
        <button type="button" className="link" title="Go back to the lab as it was" onClick={() => workspace.undo()}>
          <Icon name="undo" size={14} /> Undo
        </button>
      )}
    </span>
  );
}

/** "Sam undid the last change: cell 5.", with a way to the cell and Redo. */
function Undone({ notice, state }: { notice: Extract<Notice, { kind: "undone" }>; state: WorkspaceState }) {
  const workspace = useWorkspace();
  const revealCell = useRevealCell();
  const who = notice.by === state.tab ? "You" : (personName(state, notice.by) ?? "Someone");
  const parts = [
    notice.changed.length === 1 ? cellLabel(state, notice.changed[0]) : count(notice.changed.length, "cell", "cells"),
    count(notice.added.length, "cell back", "cells back"),
    count(notice.removed, "cell removed", "cells removed"),
  ].filter(Boolean);
  const first = notice.changed[0] ?? notice.added[0];
  const undid = notice.direction === "undo";
  return (
    <span className="toast-text">
      {who} {undid ? "undid" : "redid"} the last change{parts.length > 0 && `: ${parts.join(", ")}`}.
      {first !== undefined && (
        <button type="button" className="link" onClick={() => revealCell(first)}>
          Show
        </button>
      )}
      {notice.undoable && (
        <button type="button" className="link" onClick={() => (undid ? workspace.redo() : workspace.undo())}>
          <Icon name={undid ? "redo" : "undo"} size={14} /> {undid ? "Redo" : "Undo"}
        </button>
      )}
    </span>
  );
}

/** "Your typing in cells 3 and 5 was replaced by Sam's edit.", with Restore mine. */
function TypingReplaced({
  notice,
  state,
}: {
  notice: Extract<Notice, { kind: "typing_replaced" }>;
  state: WorkspaceState;
}) {
  const workspace = useWorkspace();
  const revealCell = useRevealCell();
  const by = notice.by;
  const whose =
    by === null
      ? "other changes"
      : "assistant" in by
        ? "the assistant's edit"
        : `${personName(state, by.tab) ?? "someone"}'s edit`;
  const stillThere = notice.lost.filter((lost) => state.cells.some((cell) => cell.id === lost.cellId));
  const where = notice.lost.length === 1 ? cellLabel(state, notice.lost[0].cellId) : cellsLabel(state, notice.lost);
  return (
    <span className="toast-text">
      Your typing in {where} was replaced by {whose}.
      {stillThere.length > 0 && (
        <>
          <button type="button" className="link" onClick={() => revealCell(stillThere[0].cellId)}>
            Show
          </button>
          <button
            type="button"
            className="link"
            title="Put back what you had typed, in place of the other change (Undo brings that back)"
            onClick={() => {
              for (const lost of stillThere) workspace.editSource(lost.cellId, lost.mine);
              workspace.dismissNotice();
            }}
          >
            <Icon name="undo" size={14} /> Restore mine
          </button>
        </>
      )}
    </span>
  );
}

/** "Another lab was opened before your typing in Day 2 reached its file.", with Copy. */
function TypingLeftBehind({ notice }: { notice: Extract<Notice, { kind: "typing_left_behind" }> }) {
  const [copied, setCopied] = useState(false);
  return (
    <span className="toast-text">
      Another lab was opened before your last typing in {notice.lab} reached its file, so it is not there.
      <button
        type="button"
        className="link"
        title="Copy what you had typed, to put it back in that lab"
        onClick={() => void navigator.clipboard.writeText(notice.texts.join("\n\n")).then(() => setCopied(true))}
      >
        {copied ? "Copied" : "Copy it"}
      </button>
    </span>
  );
}

/** The name of the person at `tab`; null if they are not connected (any more). */
function personName(state: WorkspaceState, tab: string | null): string | null {
  return state.people.find((person) => person.tab === tab)?.name ?? null;
}

/** "cells 3 and 5": several cells by their positions. */
function cellsLabel(state: WorkspaceState, lost: readonly { cellId: string }[]): string {
  const numbers = lost.map(({ cellId }) => cellLabel(state, cellId).replace(/^cell /, ""));
  return `cells ${numbers.slice(0, -1).join(", ")} and ${numbers.at(-1)}`;
}

/** "cell 5": a cell by its position, which is what the participant sees. */
function cellLabel(state: WorkspaceState, cellId: string): string {
  const index = state.cells.findIndex((cell) => cell.id === cellId);
  return index < 0 ? "a cell" : `cell ${index + 1}`;
}

/** "2 cells changed"; "" for none. */
function count(n: number, one: string, many: string): string {
  return n === 0 ? "" : `${n} ${n === 1 ? one : many}`;
}

/** Shown while the connection is down. Edits typed meanwhile are kept and sent when it is back. */
export function ReconnectingBanner() {
  return (
    <div className="banner" role="status">
      <span className="spinner" aria-hidden="true" /> Connection to Workspace lost. Reconnecting…
    </div>
  );
}

/**
 * The kernel could not start, or it died (out of memory, say). The server's
 * message says which and what to do; either way the way on is a restart.
 */
export function KernelFailure({ kernel }: { kernel: KernelState }) {
  const workspace = useWorkspace();
  return (
    <div className="banner failure" role="alert">
      <strong>Python is not running, so cells cannot run.</strong>
      {kernel.message && <p className="banner-message">{kernel.message}</p>}
      <button type="button" className="button" onClick={() => workspace.restart()}>
        <Icon name="restart" size={14} /> Restart Python
      </button>
    </div>
  );
}

/**
 * The lab is not being saved. It stays for as long as that is so, because
 * work typed meanwhile exists only in this session.
 */
export function OutdatedBanner() {
  return (
    <div className="banner" role="status">
      Workspace was updated. Reload this page to get the new version.
      <button type="button" className="button" onClick={() => window.location.reload()}>
        <Icon name="restart" size={14} /> Reload
      </button>
    </div>
  );
}

export function SaveFailure({ message }: { message: string }) {
  return (
    <div className="banner failure" role="alert">
      <strong>Your work is not being saved.</strong>
      <p className="banner-message">{message}</p>
    </div>
  );
}

/** The whole page when the server turned this page away (see server/access.py). */
export function ConnectionRefused() {
  return (
    <main className="standalone-message">
      <h1>Workspace refused this page</h1>
      <p>
        Workspace only answers its own page, at the <code>http://localhost:…/</code> address printed in the terminal
        when it started. Open that address.
      </p>
    </main>
  );
}
