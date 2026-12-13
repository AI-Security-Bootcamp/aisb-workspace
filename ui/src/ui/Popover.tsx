import { type ReactNode, useEffect, useRef, useState } from "react";

interface PopoverProps {
  /** Draws the button that opens the popover. */
  trigger(open: boolean, toggle: () => void): ReactNode;
  /** The popover's content; call `close` once the participant has chosen something. */
  children(close: () => void): ReactNode;
  align?: "left" | "right";
  className?: string;
}

/** A small panel that drops down from a button and closes on Escape or a click elsewhere. */
export function Popover({ trigger, children, align = "right", className = "" }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const anchor = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (!anchor.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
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
      {open && <div className={`popover ${align} ${className}`}>{children(() => setOpen(false))}</div>}
    </span>
  );
}
