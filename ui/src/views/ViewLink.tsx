import type { MouseEvent, ReactNode } from "react";
import { useOpenView, useWorkspaceState } from "../context";
import type { View } from "../protocol";
import { viewAddress } from "./address";

interface ViewLinkProps {
  view: View;
  className: string;
  onOpen?(): void;
  children: ReactNode;
}

/**
 * Opens a view beside the lab. It is a link to the view's own address, so a Ctrl- or Cmd-click,
 * a middle click and the browser's own menu open it in a new tab. A view that forbids being
 * shown in a frame opens there in any case.
 */
export function ViewLink({ view, className, onOpen, children }: ViewLinkProps) {
  const state = useWorkspaceState();
  const openView = useOpenView();
  const address = viewAddress(view, state);
  const openBeside = () => {
    openView(view.name);
    onOpen?.();
  };
  if (address.kind !== "page") {
    // There is no page to open yet: the panel says what to do.
    return (
      <button type="button" className={className} onClick={openBeside}>
        {children}
      </button>
    );
  }
  const onClick = (event: MouseEvent) => {
    if (view.unframed || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openBeside();
  };
  return (
    <a
      className={className}
      href={address.url}
      target="_blank"
      rel="noopener noreferrer"
      title={view.unframed ? "Open in a new tab" : "Open beside the lab (Ctrl- or Cmd-click: in a new tab)"}
      onClick={onClick}
    >
      {children}
    </a>
  );
}
