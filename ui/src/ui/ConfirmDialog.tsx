import { type ReactNode, useEffect, useRef } from "react";
import { createPortal } from "react-dom";

interface ConfirmDialogProps {
  title: string;
  children: ReactNode;
  confirmLabel: string;
  onConfirm(): void;
  onCancel(): void;
}

/** Asks before an action that throws something away. Escape or a click outside cancels. */
export function ConfirmDialog({ title, children, confirmLabel, onConfirm, onCancel }: ConfirmDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);

  // A <dialog> opened with showModal() keeps focus inside it and dims the page.
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);

  // Drawn at the top of the page, not inside whatever asked: a dialog inside something
  // that is hidden (a cell's toolbar once the pointer has left it) would be hidden with it.
  return createPortal(
    <dialog
      ref={dialog}
      className="dialog"
      onCancel={onCancel}
      onClick={(event) => event.target === dialog.current && onCancel()}
    >
      <h2>{title}</h2>
      <div className="dialog-body">{children}</div>
      <div className="dialog-actions">
        <button type="button" className="button" onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="button primary" onClick={onConfirm} autoFocus>
          {confirmLabel}
        </button>
      </div>
    </dialog>,
    document.body,
  );
}
