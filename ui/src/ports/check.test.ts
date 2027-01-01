// @vitest-environment jsdom
//
// Whether the browser opens relayed addresses, told from what a probe request does.

import { describe, expect, it, vi } from "vitest";
import { relayedAddressesWork } from "./check";

const page = { protocol: "http:", port: "8765" } as Location;
const PROBE = "http://8765.localhost:8765/.aisb-workspace-check";

/** A fetch that answers some URLs and fails others with a network error, as a name that does not resolve. */
function fakeFetch(answer: (url: string, call: number) => boolean) {
  let calls = 0;
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input);
    if (answer(url, calls++)) return new Response(null, { status: 204 });
    throw new TypeError("Failed to fetch");
  });
}

describe("telling whether relayed addresses open", () => {
  it("says yes when the probe gets any answer", async () => {
    const fetcher = fakeFetch(() => true);
    expect(await relayedAddressesWork(fetcher, page, 0)).toBe(true);
    expect(fetcher).toHaveBeenCalledWith(PROBE, { mode: "no-cors", credentials: "omit", cache: "no-store" });
  });

  it("says no when the probe fails twice but Workspace itself answers", async () => {
    expect(
      await relayedAddressesWork(
        fakeFetch((url) => url !== PROBE),
        page,
        0,
      ),
    ).toBe(false);
  });

  it("says yes when only the first try fails", async () => {
    expect(
      await relayedAddressesWork(
        fakeFetch((_, call) => call > 0),
        page,
        0,
      ),
    ).toBe(true);
  });

  it("cannot tell when Workspace does not answer either, so the page changes nothing", async () => {
    expect(
      await relayedAddressesWork(
        fakeFetch(() => false),
        page,
        0,
      ),
    ).toBeNull();
  });
});
