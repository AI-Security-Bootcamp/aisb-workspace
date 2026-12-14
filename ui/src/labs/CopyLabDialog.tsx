// "Copy this lab": a copy to work on alone, in a second Workspace or here.

import { useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspace } from "../context";
import type { CopiedLab } from "../protocol";

export function CopyLabDialog({ onClose }: { onClose(): void }) {
  const workspace = useWorkspace();
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [owner, setOwner] = useState(workspace.savedName());
  const [copied, setCopied] = useState<CopiedLab | null>(null);
  const [busy, setBusy] = useState(false);

  useLayoutEffect(() => {
    dialog.current?.showModal();
  }, []);

  const close = () => {
    dialog.current?.close();
    onClose();
  };

  const copy = async () => {
    setBusy(true);
    setCopied(await workspace.copyLab(owner));
    setBusy(false);
  };

  // At the top of the page, like the other dialogs (see ConfirmDialog).
  return createPortal(
    <dialog ref={dialog} className="dialog" aria-labelledby={titleId} onCancel={close}>
      <h2 id={titleId}>{copied ? "Copy made" : "Copy this lab"}</h2>
      {copied === null ? (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void copy();
          }}
        >
          <div className="dialog-body">
            <p>
              A copy of the lab as it is now, next to this one, for working on your own. Code and notes are copied;
              outputs and the assistant's chat are not.
            </p>
            <input
              className="name-input"
              value={owner}
              maxLength={40}
              placeholder="Whose copy (your name)"
              aria-label="Whose copy"
              autoFocus
              onChange={(event) => setOwner(event.target.value)}
            />
          </div>
          <div className="dialog-actions">
            <button type="button" className="button" onClick={close}>
              Cancel
            </button>
            <button type="submit" className="button primary" disabled={busy || !owner.trim()}>
              Copy
            </button>
          </div>
        </form>
      ) : (
        <>
          <div className="dialog-body">
            <p>
              Saved as <code>{copied.path}</code>. To work on it in a Workspace of your own (with its own Python and
              assistant), run this in a terminal in the repository:
            </p>
            <pre className="copy-command">{copied.port_fixed ? `${copied.command} --port 8780` : copied.command}</pre>
            {copied.port_fixed && (
              <p>This Workspace has a fixed port, so the second one needs another free one (8780 is an example).</p>
            )}
            <p>
              Files the lab itself writes next to it (in Day 2: <code>prompts/</code> and <code>logs/</code>) are shared
              with the original: avoid running the same exercise in both at the same moment.
            </p>
          </div>
          <div className="dialog-actions">
            <button
              type="button"
              className="button"
              title="Opens the copy in this Workspace, for everyone connected to it"
              onClick={() => {
                close();
                void workspace.openLab(copied.path);
              }}
            >
              Open it here
            </button>
            <button type="button" className="button primary" onClick={close}>
              Done
            </button>
          </div>
        </>
      )}
    </dialog>,
    document.body,
  );
}
