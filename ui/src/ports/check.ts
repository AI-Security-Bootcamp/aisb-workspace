// Whether this browser opens `<port>.localhost` addresses, where Workspace relays the
// lab's servers (see address.ts). Chrome, Edge and Firefox send every *.localhost name
// to this computer; Safari does not, and the relayed addresses then lead nowhere.

import { serverUrl } from "../connection";
import { portUrl } from "./address";

/** Answered by the server on any `<port>.localhost` it does not relay (server/proxy.py). */
const CHECK_PATH = "/.aisb-workspace-check";

/**
 * True if the browser opens relayed addresses, false if not, and null if it cannot tell
 * (Workspace itself did not answer either): then the page keeps offering them, as that is
 * right for most browsers. Asks twice before saying no.
 */
export async function relayedAddressesWork(
  fetcher: typeof fetch = fetch,
  page: Location = window.location,
  retryAfterMs = 1000,
): Promise<boolean | null> {
  // Workspace's own port as the label: never relayed, so the server answers it itself.
  const ownPort = Number(page.port) || (page.protocol === "https:" ? 443 : 80);
  const probe = portUrl(ownPort, CHECK_PATH, page);
  if (await answers(fetcher, probe)) return true;
  await new Promise((resolve) => setTimeout(resolve, retryAfterMs));
  if (await answers(fetcher, probe)) return true;
  // No answer twice: the name does not resolve, unless Workspace is unreachable just now.
  return (await answers(fetcher, serverUrl("").href)) ? false : null;
}

/** Whether `url` answers at all. `no-cors`: a plain GET, no preflight, and no credentials sent. */
async function answers(fetcher: typeof fetch, url: string): Promise<boolean> {
  try {
    await fetcher(url, { mode: "no-cors", credentials: "omit", cache: "no-store" });
    return true;
  } catch {
    return false; // a name that does not resolve is a network error
  }
}
