// Which Workspace this is, for someone who reached the wrong one (an old port forward,
// say): one checkout may run several (see README, "Running a lab").

import type { InstanceLabel as Label } from "../protocol";

/** How much of a checkout's path the top bar shows: the end, which tells checkouts apart. */
const SHOWN_PATH = 24;

/** `~/aisb`, or `~/aisb · alice` for a Workspace started with `--name alice`. */
export function instanceText(label: Label): string {
  return label.name ? `${label.checkout} · ${label.name}` : label.checkout;
}

/** A long path, shortened from its start: `…/user3/aisb`. */
export function shortPath(path: string): string {
  return path.length <= SHOWN_PATH ? path : `…${path.slice(path.length - SHOWN_PATH + 1)}`;
}

export function InstanceLabel({ label }: { label: Label | null }) {
  if (label === null) return null;
  const where = label.name ? `${label.checkout}, as “${label.name}”` : label.checkout;
  return (
    <span className="instance-label" title={`This Workspace runs in ${where}`}>
      {shortPath(label.checkout)}
      {label.name && <strong> · {label.name}</strong>}
    </span>
  );
}
