import { describe, expect, it } from "vitest";
import { forwardedByHandUrl, portUrl, relayedLink, sshForwardCommand } from "./address";

// Workspace's page, as the browser has it.
const page = { protocol: "http:", port: "8765" } as Location;

describe("addresses of forwarded ports", () => {
  it("opens a port as its own site under localhost, through Workspace's port", () => {
    expect(portUrl(7575, "/", page)).toBe("http://7575.localhost:8765/");
    expect(portUrl(7575, "/logs?x=1", page)).toBe("http://7575.localhost:8765/logs?x=1");
  });

  it("opens addresses of the machine itself through Workspace", () => {
    for (const host of ["localhost", "127.0.0.1", "0.0.0.0", "[::1]"]) {
      expect(relayedLink(`http://${host}:7575/#/logs`, page)).toEqual({
        port: 7575,
        url: "http://7575.localhost:8765/#/logs",
      });
    }
    expect(relayedLink("http://127.0.0.1:7575", page)).toEqual({ port: 7575, url: "http://7575.localhost:8765/" });
  });

  it("leaves other addresses alone", () => {
    expect(relayedLink("https://inspect.aisi.org.uk/", page)).toBeNull();
    expect(relayedLink("http://localhost/", page)).toBeNull();
    expect(relayedLink("http://localhost:99999/", page)).toBeNull();
    expect(relayedLink("http://localhost.evil.example:7575/", page)).toBeNull();
  });
});

describe("a port forwarded by hand, where relayed addresses do not open", () => {
  it("is forwarded with the same command the command line prints, and opened at localhost", () => {
    expect(sshForwardCommand(7575)).toBe("ssh -N -L 7575:localhost:7575 <host>");
    expect(forwardedByHandUrl(7575)).toBe("http://localhost:7575/");
  });
});
