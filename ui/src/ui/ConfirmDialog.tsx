import { type ReactNode, useId, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";

interface ConfirmDialogProps {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  onConfirm(): void;
  onCancel(): void;
}

/**
 * Asks before an action that throws something away. Escape or a click outside
 * cancels, and so does Enter straight away: the keyboard starts on Cancel,
 * because what is confirmed here cannot always be brought back.
 */
export function ConfirmDialog({ title, children, confirmLabel, onConfirm, onCancel }: ConfirmDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const titleId = useId();

  // A <dialog> opened with showModal() keeps focus inside it and dims the page.
  // A layout effect, so that closing happens while the dialog is still in the
  // page: only then can focus go back to where it was.
  useLayoutEffect(() => {
    const element = dialog.current!;
    const opener = document.activeElement;
    element.showModal();
    cancel.current?.focus();
    return () => {
      element.close();
      // Back to the button that asked, so the keyboard carries on from there.
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus();
    };
  }, []);

  // Drawn at the top of the page, not inside whatever asked: a dialog inside something
  // that is hidden (a cell's toolbar once the pointer has left it) would be hidden with it.
  return createPortal(
    <dialog
      ref={dialog}
      className="dialog"
      aria-labelledby={titleId}
      onCancel={onCancel}
      onClick={(event) => event.target === dialog.current && onCancel()}
    >
      <h2 id={titleId}>{title}</h2>
      <div className="dialog-body">{children}</div>
      <div className="dialog-actions">
        <button ref={cancel} type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="button primary" onClick={onConfirm}>
          {confirmLabel}
        </button>
      </div>
    </dialog>,
    document.body,
  );
}
