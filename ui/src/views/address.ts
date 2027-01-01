// Where a view opens: a page the assistant made, which Workspace serves at a host name of its
// own (server/view_sites.py), as it does forwarded ports (see ports/address.ts).

export function viewUrl(name: string, page: Location = window.location): string {
  const workspacePort = page.port ? `:${page.port}` : "";
  return `${page.protocol}//view-${name}.localhost${workspacePort}/`;
}
