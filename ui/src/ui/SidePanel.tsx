import type { ReactNode } from "react";
import { IconButton } from "./IconButton";

interface SidePanelProps {
  title: ReactNode;
  /** Names the panel for screen readers, e.g. "File viewer". */
  label: string;
  onClose(): void;
  children: ReactNode;
}

/**
 * The panel on the right of the notebook. The file viewer lives here; anything
 * else that belongs beside the notebook can use the same frame.
 */
export function SidePanel({ title, label, onClose, children }: SidePanelProps) {
  return (
    <aside className="side-panel" aria-label={label}>
      <header className="side-panel-header">
        <span className="side-panel-title">{title}</span>
        <IconButton icon="x" label="Close" onClick={onClose} />
      </header>
      <div className="side-panel-body">{children}</div>
    </aside>
  );
}
