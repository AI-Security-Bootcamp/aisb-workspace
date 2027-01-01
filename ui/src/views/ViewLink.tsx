import type { MouseEvent, ReactNode } from "react";
import { useOpenView } from "../context";
import { viewUrl } from "./address";

interface ViewLinkProps {
  name: string;
  className: string;
  onOpen?(): void;
  children: ReactNode;
}

/**
 * Opens a view beside the lab. It is a link to the view's own address, so a Ctrl- or Cmd-click,
 * a middle click and the browser's own menu open it in a new tab.
 */
export function ViewLink({ name, className, onOpen, children }: ViewLinkProps) {
  const openView = useOpenView();
  const onClick = (event: MouseEvent) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    openView(name);
    onOpen?.();
  };
  return (
    <a
      className={className}
      href={viewUrl(name)}
      target="_blank"
      rel="noopener noreferrer"
      title="Open beside the lab (Ctrl- or Cmd-click: in a new tab)"
      onClick={onClick}
    >
      {children}
    </a>
  );
}
