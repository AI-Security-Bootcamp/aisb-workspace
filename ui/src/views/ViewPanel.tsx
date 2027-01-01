import { useState } from "react";
import type { View } from "../protocol";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import { viewUrl } from "./address";

/**
 * What a view may do in its frame: all an ordinary page may, in its own origin, except replace
 * Workspace's page in this tab (`allow-top-navigation`).
 */
const ALLOWED =
  "allow-scripts allow-same-origin allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox";

/** A view in the side panel. `reloads` counts the participant's Reloads. */
export function ViewPanel({ view, reloads }: { view: View; reloads: number }) {
  // A new key makes a new frame, which loads the page afresh.
  return (
    <iframe
      key={`${view.name}/${view.revision}/${reloads}`}
      className="view-frame"
      title={view.title}
      src={viewUrl(view.name)}
      sandbox={ALLOWED}
    />
  );
}

/** The panel's controls while a view is in front. */
export function ViewActions({ name, onReload }: { name: string; onReload(): void }) {
  return (
    <>
      <IconButton icon="restart" size={14} label="Reload the page" onClick={onReload} />
      <a className="link" href={viewUrl(name)} target="_blank" rel="noopener noreferrer">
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
