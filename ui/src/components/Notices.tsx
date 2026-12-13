import { useEffect } from "react";
import { useWorkspace } from "../context";
import type { KernelState } from "../protocol";
import type { Notice } from "../store";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";

const NOTICE_LIFETIME_MS = 12_000;

/** A short message at the bottom of the page: "Cell deleted" with Undo, or why an action was refused. */
export function NoticeToast({ notice }: { notice: Notice | null }) {
  const workspace = useWorkspace();

  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => workspace.dismissNotice(), NOTICE_LIFETIME_MS);
    return () => window.clearTimeout(timer);
  }, [notice, workspace]);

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
      ) : (
        notice.message
      )}
      <IconButton className="link" icon="x" label="Dismiss" size={13} onClick={() => workspace.dismissNotice()} />
    </div>
  );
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
