import { useState } from "react";
import type { View } from "../protocol";
import { ForwardByHand, NO_RELAY_REASON } from "../ports/ForwardByHand";
import { Icon } from "../ui/Icon";
import { IconButton } from "../ui/IconButton";
import type { ViewAddress } from "./address";

/**
 * What a view may do in its frame: all an ordinary page may, in its own origin, except replace
 * Workspace's page in this tab (`allow-top-navigation`).
 */
const ALLOWED =
  "allow-scripts allow-same-origin allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox";

interface ViewPanelProps {
  view: View;
  address: ViewAddress;
  /** Counts the participant's Reloads. */
  reloads: number;
  /** The assistant is at work, perhaps starting this view's server again. */
  assistantBusy: boolean;
  /** Has the assistant start the view's server again; null without an assistant. */
  onRestart: (() => void) | null;
}

/** A view in the side panel, or why it cannot be shown there. */
export function ViewPanel({ view, address, reloads, assistantBusy, onRestart }: ViewPanelProps) {
  if (address.kind === "stopped") {
    return (
      <div className="side-panel-message">
        <p>The server for this page is not running.</p>
        {onRestart && assistantBusy && <p>The assistant is working. If it starts the server, the page appears here.</p>}
        {onRestart && !assistantBusy && (
          <button type="button" className="button assistant" onClick={onRestart}>
            <Icon name="sparkle" size={14} /> Ask the assistant to start it again
          </button>
        )}
      </div>
    );
  }
  if (address.kind === "by_hand") {
    return (
      <p className="side-panel-message">
        {NO_RELAY_REASON} <ForwardByHand port={address.port} />
      </p>
    );
  }
  if (view.unframed) return <p className="side-panel-message">This page only opens in a tab of its own.</p>;
  // A new key makes a new frame, which loads the page afresh.
  return (
    <iframe
      key={`${address.url}/${view.revision}/${reloads}`}
      className="view-frame"
      title={view.title}
      src={address.url}
      sandbox={ALLOWED}
    />
  );
}

/** The panel's controls while a view is in front. */
export function ViewActions({ address, onReload }: { address: ViewAddress; onReload(): void }) {
  if (address.kind !== "page") return null;
  return (
    <>
      <IconButton icon="restart" size={14} label="Reload the page" onClick={onReload} />
      <a className="link" href={address.url} target="_blank" rel="noopener noreferrer">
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
