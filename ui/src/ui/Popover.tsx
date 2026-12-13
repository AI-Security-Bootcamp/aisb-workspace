import { type ReactNode, useEffect, useRef, useState } from "react";

interface PopoverProps {
  /** Draws the button that opens the popover. */
  trigger(open: boolean, toggle: () => void): ReactNode;
  /** The popover's content; call `close` once the participant has chosen something. */
  children(close: () => void): ReactNode;
  align?: "left" | "right";
  className?: string;
}

/**
 * A small panel that drops down from a button and closes on Escape or a click
 * elsewhere. If the keyboard was inside it when it closes, focus goes back to
 * the button, so it is never left on nothing.
 */
export function Popover({ trigger, children, align = "right", className = "" }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);

  const close = () => {
    const panel = anchor.current?.querySelector(".popover");
    // The trigger is the first button inside the anchor.
    if (panel?.contains(document.activeElement)) anchor.current?.querySelector("button")?.focus();
    setOpen(false);
  };

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!anchor.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  return (
    <span className="popover-anchor" ref={anchor}>
      {trigger(open, () => setOpen(!open))}
      {open && <div className={`popover ${align} ${className}`}>{children(close)}</div>}
    </span>
  );
}
