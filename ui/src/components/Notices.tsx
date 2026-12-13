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
    <div className={`toast ${notice.kind}`} role="status">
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

/** The kernel could not start: say so and show why. Fixing the cause is up to the participant. */
export function KernelFailure({ kernel }: { kernel: KernelState }) {
  return (
    <div className="banner failure" role="alert">
      <strong>Python could not start, so cells cannot run.</strong>
      {kernel.message && <pre>{kernel.message}</pre>}
      <span>Once the cause is dealt with, press Restart to try again.</span>
    </div>
  );
}

/** The whole page when the server turned this browser away. */
export function AccessNeeded() {
  return (
    <main className="standalone-message">
      <h1>This Workspace needs its access link</h1>
      <p>
        Open the full link that was printed in the terminal when Workspace started. It ends in <code>?token=…</code>
      </p>
    </main>
  );
}
