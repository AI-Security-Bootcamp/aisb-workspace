// Where a view opens: a page the assistant made. Workspace serves one made of files at a host
// name of its own (server/view_sites.py), as it does forwarded ports (see ports/address.ts);
// one with a server opens at that server's port.

import { serverUrl } from "../connection";
import { portUrl } from "../ports/address";
import type { Forward, View } from "../protocol";

export type ViewAddress =
  | { kind: "page"; url: string }
  /** Its server is not running. */
  | { kind: "stopped" }
  /** This browser opens no relayed addresses: the participant has to forward the server's port. */
  | { kind: "by_hand"; port: number };

/** What decides where a view opens; the page's state has it all. */
interface Surroundings {
  /** The open lab's path. */
  path: string;
  ports: Forward[] | null;
  /** False in a browser that does not open `*.localhost` addresses (see ports/check.ts). */
  relayedAddressesWork: boolean;
}

export function viewAddress(
  view: View,
  { path, ports, relayedAddressesWork }: Surroundings,
  page: Location = window.location,
): ViewAddress {
  if (view.kind === "files") {
    if (relayedAddressesWork) {
      const workspacePort = page.port ? `:${page.port}` : "";
      return { kind: "page", url: `${page.protocol}//view-${view.name}.localhost${workspacePort}/` };
    }
    // From Workspace's own address, in a sandbox: enough for a page in one file. The revision
    // keeps the browser from showing an earlier one.
    const lab = path.split("/").at(-1);
    const file = `files/.aisb-workspace/views/${lab}/${view.name}/index.html?revision=${view.revision}`;
    return { kind: "page", url: serverUrl(file).href };
  }
  const forward = ports?.find(({ server }) => server?.name === view.name && server.lab === path);
  if (forward === undefined) return { kind: "stopped" };
  return relayedAddressesWork
    ? { kind: "page", url: portUrl(forward.port, "/", page) }
    : { kind: "by_hand", port: forward.port };
}
