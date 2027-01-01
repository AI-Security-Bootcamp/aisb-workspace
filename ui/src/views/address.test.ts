import { describe, expect, it } from "vitest";
import type { Forward, View } from "../protocol";
import { viewUrl } from "./address";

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

describe("where a view opens", () => {
  it("is a host name of its own for a page made of files", () => {
    expect(viewUrl(files, "a.py", [], PAGE)).toBe("http://view-roc.localhost:8765/");
  });

  it("is the port of its server, and not that of another lab's server of the same name", () => {
    const forwards = [forward(8001, "b.py", "live"), forward(8002, "a.py", "live")];
    expect(viewUrl(server, "a.py", forwards, PAGE)).toBe("http://8002.localhost:8765/");
    expect(viewUrl(server, "c.py", forwards, PAGE)).toBeNull();
  });
});
