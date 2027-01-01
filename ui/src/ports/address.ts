// Addresses of forwarded ports. Workspace relays a port on its machine at
// http://<port>.localhost:<Workspace's port>/ (see server/proxy.py): browsers send
// every *.localhost name to this computer, where the participant forwarded
// Workspace's port, so the address works wherever Workspace's own page does.

/** Where the browser opens `port` of the server's machine; `path` keeps the rest of an address. */
export function portUrl(port: number, path = "/", page: Location = window.location): string {
  const workspacePort = page.port ? `:${page.port}` : "";
  return `${page.protocol}//${port}.localhost${workspacePort}${path}`;
}

/**
 * Where `port` opens once forwarded over SSH by hand: for a browser that does not open
 * relayed addresses (see check.ts).
 */
export function forwardedByHandUrl(port: number): string {
  return `http://localhost:${port}/`;
}

/** The command that forwards `port` from the participant's laptop; `<host>` is the SSH host they connect to. */
export function sshForwardCommand(port: number): string {
  return `ssh -N -L ${port}:localhost:${port} <host>`;
}

// http://localhost:7575/…, http://127.0.0.1:7575, http://0.0.0.0:7575 or http://[::1]:7575: the machine itself.
const MACHINE_ADDRESS = /^https?:\/\/(?:localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1\]):(\d{1,5})(\/.*)?$/i;

/**
 * A link to a server on the machine, as printed in the terminal, as the port and the address
 * that opens it through Workspace; null for a link anywhere else.
 */
export function relayedLink(url: string, page: Location = window.location): { port: number; url: string } | null {
  const match = MACHINE_ADDRESS.exec(url);
  const port = match ? Number(match[1]) : 0;
  if (!match || port < 1 || port > 65535) return null;
  return { port, url: portUrl(port, match[2] ?? "/", page) };
}
