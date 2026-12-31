// @vitest-environment jsdom
//
// The heartbeat: a connection that stalls without closing is given up and made again.

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Connection, type ConnectionStatus, PING_TIMEOUT_MS, QUIET_BEFORE_PING_MS } from "./connection";

/** A WebSocket that the test opens, answers and inspects. */
class FakeSocket {
  static readonly OPEN = 1;
  static made: FakeSocket[] = [];
  readyState = 0;
  sent: Record<string, unknown>[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((message: { data: string }) => void) | null = null;
  onclose: ((close: { code: number }) => void) | null = null;

  constructor() {
    FakeSocket.made.push(this);
  }
  send(data: string) {
    this.sent.push(JSON.parse(data));
  }
  close() {
    this.closed = true;
  }
  open() {
    this.readyState = FakeSocket.OPEN;
    this.onopen?.();
  }
  receive(event: object) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }
  pings() {
    return this.sent.filter((message) => message.op === "ping");
  }
}

let statuses: ConnectionStatus[];

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("WebSocket", FakeSocket);
  FakeSocket.made = [];
  statuses = [];
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

function connected(): FakeSocket {
  new Connection(
    () => {},
    (status) => statuses.push(status),
  );
  const socket = FakeSocket.made.at(-1)!;
  socket.open();
  return socket;
}

describe("the connection's heartbeat", () => {
  it("gives up a connection whose ping goes unanswered, and connects again", () => {
    const socket = connected();

    vi.advanceTimersByTime(QUIET_BEFORE_PING_MS);
    expect(socket.pings()).toHaveLength(1);
    expect(socket.pings()[0]).not.toHaveProperty("lab");

    vi.advanceTimersByTime(PING_TIMEOUT_MS);
    expect(socket.closed).toBe(true);
    expect(statuses.at(-1)).toBe("reconnecting");

    vi.advanceTimersByTime(1000);
    expect(FakeSocket.made).toHaveLength(2);
  });

  it("takes any message from the server as a sign of life", () => {
    const socket = connected();

    for (let second = 0; second < 60; second += 5) {
      vi.advanceTimersByTime(5000);
      socket.receive({ type: "presence", tabs: [] }); // a busy connection: no ping needed
    }
    expect(socket.pings()).toHaveLength(0);

    vi.advanceTimersByTime(QUIET_BEFORE_PING_MS);
    socket.receive({ type: "reply", req: socket.pings()[0].req });
    vi.advanceTimersByTime(PING_TIMEOUT_MS); // past the deadline the answered ping had
    expect(socket.closed).toBe(false);
    expect(statuses).toEqual(["open"]);
  });

  it("does not give up just because a timer ran late, as in a hidden tab", () => {
    const socket = connected();

    vi.setSystemTime(Date.now() + 60_000); // a minute passes with no tick at all
    vi.advanceTimersByTime(QUIET_BEFORE_PING_MS / 2); // then one late tick
    expect(socket.closed).toBe(false);
    expect(socket.pings()).toHaveLength(1); // it asks instead of giving up

    socket.receive({ type: "reply", req: socket.pings()[0].req });
    vi.advanceTimersByTime(PING_TIMEOUT_MS);
    expect(socket.closed).toBe(false);
  });

  it("fails the requests waiting on a connection it gives up", async () => {
    const socket = connected();
    const connection = new Connection(
      () => {},
      () => {},
    );
    const second = FakeSocket.made.at(-1)!;
    second.open();
    const waiting = connection.request("undo", {});

    vi.advanceTimersByTime(QUIET_BEFORE_PING_MS + PING_TIMEOUT_MS);

    await expect(waiting).rejects.toMatchObject({ code: "disconnected" });
    expect(socket.closed && second.closed).toBe(true);
  });
});
