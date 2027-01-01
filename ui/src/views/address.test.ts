import { describe, expect, it, vi } from "vitest";
import type { Forward, View } from "../protocol";
import { viewAddress } from "./address";

const PAGE = { protocol: "http:", port: "8765" } as Location;
const files: View = { name: "roc", title: "ROC", revision: 1, kind: "files", unframed: false };
const server: View = { ...files, name: "live", kind: "server" };
const forward = (port: number, lab: string, name: string): Forward => ({
  port,
  label: "python serve.py",
  added: false,
  listening: true,
  server: { lab, name },
});

const LAB = { path: "day2/a.py", ports: [], relayedAddressesWork: true };

describe("where a view opens", () => {
  it("is a host name of its own for a page made of files", () => {
    expect(viewAddress(files, LAB, PAGE)).toEqual({ kind: "page", url: "http://view-roc.localhost:8765/" });
  });

  it("is the port of its server, and not that of another lab's server of the same name", () => {
    const ports = [forward(8001, "day2/b.py", "live"), forward(8002, "day2/a.py", "live")];
    expect(viewAddress(server, { ...LAB, ports }, PAGE)).toEqual({
      kind: "page",
      url: "http://8002.localhost:8765/",
    });
    expect(viewAddress(server, { ...LAB, ports: [ports[0]] }, PAGE)).toEqual({ kind: "stopped" });
  });

  it("is Workspace's own address, or a port to forward, in a browser without *.localhost", () => {
    vi.stubGlobal("document", { baseURI: "http://localhost:8765/" });
    const ports = [forward(8002, "day2/a.py", "live")];
    const safari = { ...LAB, ports, relayedAddressesWork: false };
    expect(viewAddress(files, safari, PAGE)).toEqual({
      kind: "page",
      url: "http://localhost:8765/files/.aisb-workspace/views/a.py/roc/index.html?revision=1",
    });
    expect(viewAddress(server, safari, PAGE)).toEqual({ kind: "by_hand", port: 8002 });
    vi.unstubAllGlobals();
  });
});
