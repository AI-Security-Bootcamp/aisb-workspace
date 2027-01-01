// Whether this page runs an older interface than the server now has: Workspace was updated while
// the page stayed open. It reconnects by itself, but only a reload brings the new interface.

/** The script this page was loaded with; null in development, where there is no build. */
function ownScript(): string | null {
  const source = document.querySelector('script[type="module"][src]')?.getAttribute("src") ?? "";
  return source.includes("assets/") ? source : null;
}

/** `served`: the name of the interface's script on the server; "" or missing if it has none. */
export function isOutdated(served: string | undefined, own: string | null = ownScript()): boolean {
  return Boolean(served) && own !== null && !own.endsWith(`/${served}`);
}
