import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { OperationError } from "./connection";
import { EditSync } from "./editSync";
import type { FieldValue } from "./protocol";

/**
 * A page and a server in miniature: the values typed and not yet confirmed,
 * and every message sent, each of which the test answers by hand.
 */
function setup() {
  const unconfirmed = new Map<string, FieldValue>();
  const sent: { id: string; field: string | null; value: FieldValue; answer(): void; refuse(error: unknown): void }[] =
    [];
  const confirmed: string[] = [];
  const failures: unknown[] = [];
  let connected = true;
  const key = (id: string, field: string | null) => (field === null ? id : `${id}.${field}`);

  const sync = new EditSync({
    isConnected: () => connected,
    unconfirmedValue: (id, field) => unconfirmed.get(key(id, field)),
    send: (id, field, value) =>
      new Promise<void>((answer, refuse) => {
        sent.push({ id, field, value, answer, refuse });
      }),
    confirmed: (id, field) => {
      confirmed.push(key(id, field));
      unconfirmed.delete(key(id, field));
    },
    failed: (error) => failures.push(error),
  });

  return {
    sync,
    sent,
    confirmed,
    failures,
    /** The participant types: the page holds the value, and the sync is told. */
    type(id: string, field: string | null, value: FieldValue, delay = 250) {
      unconfirmed.set(key(id, field), value);
      sync.schedule(id, field, delay);
    },
    values: () => sent.map((message) => message.value),
    disconnect: () => (connected = false),
    /** A new connection: everything still unconfirmed is handed over to be sent again. */
    reconnect() {
      connected = true;
      sync.reconnected(
        [...unconfirmed.keys()].map((entry) => ({ id: entry.split(".")[0], field: entry.split(".")[1] ?? null })),
      );
    },
    forget: (id: string, field: string | null) => unconfirmed.delete(key(id, field)),
  };
}

/** Let the promise callbacks of answered messages run. */
const settle = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("sending what is typed", () => {
  it("waits for a pause, then sends the latest text once", () => {
    const page = setup();
    page.type("c01", null, "a");
    vi.advanceTimersByTime(200);
    page.type("c01", null, "ab");
    vi.advanceTimersByTime(200);
    page.type("c01", null, "abc");
    expect(page.values()).toEqual([]);

    vi.advanceTimersByTime(250);
    expect(page.values()).toEqual(["abc"]);
  });

  it("sends a choice at once", () => {
    const page = setup();
    page.type("c01", "model", "large", 0);
    expect(page.values()).toEqual(["large"]);
  });

  it("keeps the edits of different cells and fields apart", () => {
    const page = setup();
    page.type("c01", null, "x = 1");
    page.type("c02", null, "y = 2");
    page.type("c02", "threshold", 0.5);
    vi.advanceTimersByTime(250);
    expect(page.sent.map(({ id, field, value }) => [id, field, value])).toEqual([
      ["c01", null, "x = 1"],
      ["c02", null, "y = 2"],
      ["c02", "threshold", 0.5],
    ]);
  });
});

describe("flush", () => {
  it("sends at once what is waiting for a pause, and only once", () => {
    const page = setup();
    page.type("c01", null, "print(1)");
    page.sync.flush();
    expect(page.values()).toEqual(["print(1)"]);

    vi.advanceTimersByTime(1000);
    expect(page.values()).toEqual(["print(1)"]);
  });

  it("can be limited to some edits: a cell's form fields before its source is typed in", () => {
    const page = setup();
    page.type("c01", "samples", 300);
    page.type("c02", "samples", 5);
    page.sync.flush((edit) => edit.id === "c01" && edit.field !== null);
    expect(page.sent.map(({ id }) => id)).toEqual(["c01"]);
  });

  it("sends nothing for an edit that someone else's change has replaced", () => {
    const page = setup();
    page.type("c01", null, "mine");
    page.forget("c01", null);
    page.sync.flush();
    expect(page.values()).toEqual([]);
  });
});

describe("confirmation", () => {
  it("comes when the server has answered", async () => {
    const page = setup();
    page.type("c01", null, "abc", 0);
    expect(page.confirmed).toEqual([]);

    page.sent[0].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("waits for the answer to the last of several messages", async () => {
    const page = setup();
    page.type("c01", null, "a", 0);
    page.type("c01", null, "ab", 0);

    page.sent[0].answer();
    await settle();
    expect(page.confirmed).toEqual([]); // an echo of "a" must not overwrite "ab" on screen

    page.sent[1].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("waits while newer typing has not been sent yet", async () => {
    const page = setup();
    page.type("c01", null, "a", 0);
    page.type("c01", null, "ab");

    page.sent[0].answer();
    await settle();
    expect(page.confirmed).toEqual([]);

    vi.advanceTimersByTime(250);
    page.sent[1].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("also ends an edit the server refused, and says why", async () => {
    const page = setup();
    page.type("c01", "samples", -1, 0);

    const refusal = new OperationError("invalid_value", "-1 is not a valid value.");
    page.sent[0].refuse(refusal);
    await settle();
    expect(page.failures).toEqual([refusal]);
    expect(page.confirmed).toEqual(["c01.samples"]);
  });
});

describe("a dropped connection", () => {
  const dropped = new OperationError("disconnected", "The connection to Workspace was lost.");

  it("holds on to what is typed meanwhile, and sends it when the connection is back", () => {
    const page = setup();
    page.disconnect();
    page.type("c01", null, "typed offline");
    vi.advanceTimersByTime(250);
    expect(page.values()).toEqual([]);

    page.reconnect();
    expect(page.values()).toEqual(["typed offline"]);
  });

  it("sends again an edit whose answer never came, without calling it refused", async () => {
    const page = setup();
    page.type("c01", null, "abc", 0);
    page.disconnect();
    page.sent[0].refuse(dropped);
    await settle();
    expect(page.failures).toEqual([]);
    expect(page.confirmed).toEqual([]);

    page.reconnect();
    expect(page.values()).toEqual(["abc", "abc"]);
    page.sent[1].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("ignores an answer that belongs to the connection before", async () => {
    const page = setup();
    page.type("c01", null, "abc", 0);
    page.disconnect();
    page.reconnect();

    page.sent[0].answer(); // late, from the old connection
    await settle();
    expect(page.confirmed).toEqual([]);

    page.sent[1].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("does not send twice what was still waiting for a pause", () => {
    const page = setup();
    page.type("c01", null, "abc");
    page.disconnect();
    page.reconnect();
    vi.advanceTimersByTime(1000);
    expect(page.values()).toEqual(["abc"]);
  });
});

describe("one source edit in flight per cell", () => {
  it("holds a newer source until the edit in flight is answered, then sends the latest", async () => {
    const page = setup();
    page.type("c01", null, "a", 0);
    page.type("c01", null, "ab", 0);
    page.type("c01", null, "abc", 0);
    expect(page.values()).toEqual(["a"]); // the next would say it was made from the text before "a"

    page.sent[0].answer();
    await settle();
    expect(page.values()).toEqual(["a", "abc"]);
    expect(page.confirmed).toEqual([]);

    page.sent[1].answer();
    await settle();
    expect(page.confirmed).toEqual(["c01"]);
  });

  it("lets a flush finish only once the held source has been sent", async () => {
    const page = setup();
    page.type("c01", null, "a", 0);
    page.type("c01", null, "ab");
    let flushed = false;
    void page.sync.flush().then(() => (flushed = true));
    await settle();
    expect(flushed).toBe(false); // a run sent now would reach the server before "ab"

    page.sent[0].answer();
    await settle();
    expect(page.values()).toEqual(["a", "ab"]);
    expect(flushed).toBe(true);
  });

  it("does not hold form fields, which carry no base", () => {
    const page = setup();
    page.type("c01", "model", "large", 0);
    page.type("c01", "model", "small", 0);
    expect(page.values()).toEqual(["large", "small"]);
  });

  it("takes a refusal because another edit got there first quietly, and confirms", async () => {
    const page = setup();
    page.type("c01", null, "mine", 0);
    page.sent[0].refuse(new OperationError("edit_conflict", "changed at the same place"));
    await settle();
    expect(page.failures).toEqual([]);
    expect(page.confirmed).toEqual(["c01"]);
  });
});
