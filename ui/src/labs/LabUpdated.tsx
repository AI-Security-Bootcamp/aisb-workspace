// The handed-out lab was updated after this copy of it was made: a banner that stays until the
// participant has decided what to do about it, and a dialog with what changed.

import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useWorkspace } from "../context";
import type { LabUpdate, LabUpdateChanges } from "../protocol";
import { DiffView } from "../review/DiffView";
import { Icon } from "../ui/Icon";

interface LabUpdatedProps {
  update: LabUpdate;
  /** Opens the chat, where the assistant says what it does; null without an assistant. */
  onAskAssistant: (() => void) | null;
  assistantRunning: boolean;
}

export function LabUpdated({ update, onAskAssistant, assistantRunning }: LabUpdatedProps) {
  const workspace = useWorkspace();
  const [changes, setChanges] = useState<LabUpdateChanges | null>(null);
  return (
    <div className="banner lab-updated" role="status">
      <span>
        <strong>This lab was updated.</strong> Your answers have not changed.
        {update.restart && " Its tests or helper files changed too: restart Python to use them."}
      </span>
      {onAskAssistant && (
        <button
          type="button"
          className="button primary"
          title="The assistant makes the lab's changes in your copy and keeps your work. You can revert each change."
          disabled={assistantRunning}
          onClick={() => {
            onAskAssistant();
            void workspace.mergeLabUpdate();
          }}
        >
          <Icon name="sparkle" size={13} /> Ask the assistant to merge
        </button>
      )}
      <button
        type="button"
        className="button"
        onClick={() => void workspace.labUpdateChanges().then((found) => found && setChanges(found))}
      >
        <Icon name="diff" size={13} /> Show changes
      </button>
      <button
        type="button"
        className="link"
        title="Hide this until the lab is updated again"
        onClick={() => void workspace.dismissLabUpdate()}
      >
        Not now
      </button>
      {changes && <ChangesDialog changes={changes} onClose={() => setChanges(null)} />}
    </div>
  );
}

function ChangesDialog({ changes, onClose }: { changes: LabUpdateChanges; onClose(): void }) {
  const workspace = useWorkspace();
  const dialog = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  return createPortal(
    <dialog ref={dialog} className="dialog wide" aria-labelledby="lab-changes" onCancel={onClose}>
      <h2 id="lab-changes">What changed in the lab</h2>
      <div className="dialog-body">
        {changes.before === null ? (
          <p>
            Git on this machine does not have the version of the lab your copy was made from, so the changes cannot be
            shown. Compare your answers with the updated lab, or ask an instructor what changed.
          </p>
        ) : (
          <>
            <p>
              To merge by hand, make the same changes to the code in your answers, then choose{" "}
              <strong>I merged it</strong>. Changed instructions are only shown here. Changed lab settings, at the top
              of the file, are taken over for you.
            </p>
            <DiffView before={changes.before} after={changes.after} />
          </>
        )}
      </div>
      <div className="dialog-actions">
        <button type="button" className="button" onClick={onClose}>
          Close
        </button>
        <button
          type="button"
          className="button primary"
          title="Your answers have the changes you want: stop telling me about this update"
          onClick={() => {
            onClose();
            void workspace.finishLabUpdate();
          }}
        >
          I merged it
        </button>
      </div>
    </dialog>,
    document.body,
  );
}
