// Where a view opens: a page the assistant made. Workspace serves one made of files at a host
// name of its own (server/view_sites.py), as it does forwarded ports (see ports/address.ts);
// one with a server opens at that server's port.

import { portUrl } from "../ports/address";
import type { Forward, View } from "../protocol";

/** The view's address; null while the server it needs is not running. `lab` is the open lab's path. */
export function viewUrl(view: View, lab: string, forwards: Forward[], page: Location = window.location): string | null {
  if (view.kind === "files") {
    const workspacePort = page.port ? `:${page.port}` : "";
    return `${page.protocol}//view-${view.name}.localhost${workspacePort}/`;
  }
  const forward = forwards.find(({ server }) => server?.name === view.name && server.lab === lab);
  return forward ? portUrl(forward.port, "/", page) : null;
}
