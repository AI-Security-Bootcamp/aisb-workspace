// For a browser that does not open relayed addresses (see check.ts): how to open a port
// anyway, by forwarding it from the participant's laptop over SSH.

import { useState } from "react";
import { forwardedByHandUrl, sshForwardCommand } from "./address";

/** Why the relayed address is not offered, in a few words, so the participant can also switch browser. */
export const NO_RELAY_REASON =
  "This browser does not open the addresses Workspace relays servers at (Chrome, Edge and Firefox do).";

/** The command to run on the laptop, with Copy (not Run: it is not for this machine), and where to go then. */
export function ForwardByHand({ port }: { port: number }) {
  const [copied, setCopied] = useState(false);
  const command = sshForwardCommand(port);
  const url = forwardedByHandUrl(port);
  return (
    <span className="forward-by-hand">
      On your laptop run <code>{command}</code>{" "}
      <button
        type="button"
        className="link"
        title="Copy the command, to run it on your laptop"
        onClick={() => void navigator.clipboard.writeText(command).then(() => setCopied(true))}
      >
        {copied ? "Copied" : "Copy"}
      </button>{" "}
      (or forward the port in VS Code&apos;s Ports panel), then open{" "}
      <a className="link" href={url} target="_blank" rel="noopener noreferrer">
        {url}
      </a>
      .
    </span>
  );
}
