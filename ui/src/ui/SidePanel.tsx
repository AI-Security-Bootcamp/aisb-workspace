import type { ReactNode } from "react";
import { IconButton } from "./IconButton";

/** One thing shown beside the notebook: the assistant's chat, a file. */
export interface SidePanelTab {
  id: string;
  title: ReactNode;
  /** The full name, when the title may be cut short. */
  tooltip?: string;
  /** Controls for the header while this tab is in front. */
  actions?: ReactNode;
  content: ReactNode;
  onClose(): void;
}

interface SidePanelProps {
  tabs: SidePanelTab[];
  /** The id of the tab in front. */
  front: string;
  onBringToFront(id: string): void;
  /** Whether the panel takes the generous width that reading code needs. */
  wide: boolean;
}

/**
 * The panel on the right of the notebook. When more than one thing is open in
 * it, they share it as tabs; each keeps its place (scroll position, a half-typed
 * message) while another is in front.
 */
export function SidePanel({ tabs, front, onBringToFront, wide }: SidePanelProps) {
  const shown = tabs.find((tab) => tab.id === front) ?? tabs.at(0);
  if (shown === undefined) return null;
  return (
    <aside className={wide ? "side-panel wide" : "side-panel"} data-front={shown.id} aria-label="Side panel">
      {/* Each title has its close button right after it, as a browser tab does; the actions are on the right. */}
      <header className="side-panel-header">
        {tabs.length === 1 ? (
          <span className="side-panel-heading">
            <span className="side-panel-title" title={shown.tooltip}>
              {shown.title}
            </span>
            <CloseButton tab={shown} />
          </span>
        ) : (
          <div className="side-panel-tabs" role="tablist">
            {tabs.map((tab) => (
              <span key={tab.id} className="side-panel-tab" data-selected={tab === shown}>
                <button
                  type="button"
                  role="tab"
                  className="side-panel-tab-name"
                  title={tab.tooltip}
                  aria-selected={tab === shown}
                  onClick={() => onBringToFront(tab.id)}
                >
                  {tab.title}
                </button>
                <CloseButton tab={tab} />
              </span>
            ))}
          </div>
        )}
        <span className="spacer" />
        {shown.actions}
      </header>
      {tabs.map((tab) => (
        <div key={tab.id} className="side-panel-body" role="tabpanel" hidden={tab !== shown}>
          {tab.content}
        </div>
      ))}
    </aside>
  );
}

function CloseButton({ tab }: { tab: SidePanelTab }) {
  return (
    <IconButton
      icon="x"
      size={13}
      className="icon-button side-panel-close"
      label={tab.tooltip ? `Close ${tab.tooltip}` : "Close"}
      onClick={tab.onClose}
    />
  );
}
