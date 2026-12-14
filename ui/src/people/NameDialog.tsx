// Asks for the name the others see. Shown once, when someone else is in the
// same Workspace, and again from your own chip in the top bar.

import { useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspace } from "../context";

/** Whether this browser was already asked (and answered or skipped). */
const ASKED_KEY = "aisb-workspace.name-asked";

export function wasAskedForName(): boolean {
  return localStorage.getItem(ASKED_KEY) !== null;
}

export function NameDialog({ onClose }: { onClose(): void }) {
  const workspace = useWorkspace();
  const dialog = useRef<HTMLDialogElement>(null);
  const [name, setName] = useState(workspace.savedName());
  const titleId = useId();

  useLayoutEffect(() => {
    dialog.current?.showModal();
  }, []);

  const close = (save: boolean) => {
    localStorage.setItem(ASKED_KEY, "yes");
    if (save) workspace.setName(name);
    dialog.current?.close();
    onClose();
  };

  // At the top of the page, like the other dialogs (see ConfirmDialog).
  return createPortal(
    <dialog ref={dialog} className="dialog" aria-labelledby={titleId} onCancel={() => close(false)}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          close(true);
        }}
      >
        <h2 id={titleId}>Your name in this Workspace</h2>
        <div className="dialog-body">
          <p>Someone else has this Workspace open. With a name, they can see which cell you are working in.</p>
          <input
            className="name-input"
            value={name}
            maxLength={40}
            placeholder="Your name"
            aria-label="Your name"
            autoFocus
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="dialog-actions">
          <button type="button" className="button" onClick={() => close(false)}>
            Skip
          </button>
          <button type="submit" className="button primary">
            Save
          </button>
        </div>
      </form>
    </dialog>,
    document.body,
  );
}
