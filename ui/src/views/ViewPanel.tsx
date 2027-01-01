import { useState } from "react";
import type { View } from "../protocol";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";

/**
 * What a view may do in its frame: all an ordinary page may, in its own origin, except replace
 * Workspace's page in this tab (`allow-top-navigation`).
 */
const ALLOWED =
  "allow-scripts allow-same-origin allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox";

interface ViewPanelProps {
  view: View;
  /** Null while the server it needs is not running. */
  url: string | null;
  /** Counts the participant's Reloads. */
  reloads: number;
}

/** A view in the side panel. */
export function ViewPanel({ view, url, reloads }: ViewPanelProps) {
  if (url === null) return <p className="side-panel-message">The server for this page is not running.</p>;
  if (view.unframed) return <p className="side-panel-message">This page only opens in a tab of its own.</p>;
  // A new key makes a new frame, which loads the page afresh.
  return (
    <iframe
      key={`${url}/${view.revision}/${reloads}`}
      className="view-frame"
      title={view.title}
      src={url}
      sandbox={ALLOWED}
    />
  );
}

/** The panel's controls while a view is in front. */
export function ViewActions({ url, onReload }: { url: string | null; onReload(): void }) {
  if (url === null) return null;
  return (
    <>
      <IconButton icon="restart" size={14} label="Reload the page" onClick={onReload} />
      <a className="link" href={url} target="_blank" rel="noopener noreferrer">
        Open in new tab <Icon name="external" size={12} />
      </a>
    </>
  );
}

/** Counts Reloads of the view `name`, from 0 again for another view. */
export function useReloads(name: string | null): [reloads: number, reload: () => void] {
  const [state, setState] = useState({ name, count: 0 });
  const count = state.name === name ? state.count : 0;
  return [count, () => setState({ name, count: count + 1 })];
}
