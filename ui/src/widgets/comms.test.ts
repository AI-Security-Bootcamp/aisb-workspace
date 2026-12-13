import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Comm, type CommContent, type CommEventFields, CommHub, type CommMessage, WIDGET_TARGET } from "./comms";

type Sent = { msgType: string; content: CommContent; buffers: string[] };

/** A hub whose transmissions are recorded, with a listener that keeps the comms the kernel opens. */
function hub(options: { listening?: boolean } = {}) {
  const sent: Sent[] = [];
  const opened: { comm: Comm; message: CommMessage }[] = [];
  const wanted = vi.fn();
  const comms = new CommHub((msgType, content, buffers) => sent.push({ msgType, content, buffers }), wanted);
  const listen = () => comms.listen((comm, message) => opened.push({ comm, message }));
  if (options.listening ?? true) listen();
  return { comms, sent, opened, wanted, listen };
}

const open = (id: string, target = WIDGET_TARGET, state: object = {}): CommEventFields => ({
  msg_type: "comm_open",
  content: { comm_id: id, target_name: target, data: { state, buffer_paths: [] } },
  metadata: { version: "2.1.0" },
  buffers: [],
});
const message = (id: string, data: object, buffers: string[] = []): CommEventFields => ({
  msg_type: "comm_msg",
  content: { comm_id: id, data },
  metadata: {},
  buffers,
});
const close = (id: string): CommEventFields => ({ msg_type: "comm_close", content: { comm_id: id }, buffers: [] });
const update = (state: object) => ({ method: "update", state, buffer_paths: [] });
const echo = (state: object) => ({ method: "echo_update", state, buffer_paths: [] });

/** Everything a comm delivers to its message listener from now on. */
function received(comm: Comm): CommMessage[] {
  const messages: CommMessage[] = [];
  comm.on_msg((delivered) => messages.push(delivered));
  return messages;
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

describe("comms the kernel opens", () => {
  it("hands each new widget comm to the listener, with the open message", () => {
    const { comms, opened } = hub();

    comms.receive(open("w1", WIDGET_TARGET, { value: 3 }));

    expect(opened).toHaveLength(1);
    expect(opened[0].comm).toMatchObject({ comm_id: "w1", target_name: WIDGET_TARGET });
    expect(opened[0].message).toMatchObject({
      header: { msg_type: "comm_open" },
      content: { data: { state: { value: 3 } } },
      metadata: { version: "2.1.0" },
    });
  });

  it("leaves comms for other purposes alone, and their messages too", () => {
    const { comms, opened } = hub();

    comms.receive(open("x1", "some.other.target"));
    comms.receive(message("x1", update({ value: 1 })));
    comms.receive(close("x1"));

    expect(opened).toEqual([]);
  });

  it("routes a message to its comm, decoding the buffers", () => {
    const { comms, opened } = hub();
    comms.receive(open("w1"));
    comms.receive(open("w2"));
    const first = received(opened[0].comm);
    const second = received(opened[1].comm);

    comms.receive(message("w2", { method: "update", state: {}, buffer_paths: [["value"]] }, ["AQID"]));

    expect(first).toEqual([]);
    expect(second).toHaveLength(1);
    expect(second[0].content.data).toMatchObject({ buffer_paths: [["value"]] });
    expect(new Uint8Array(second[0].buffers[0].buffer)).toEqual(new Uint8Array([1, 2, 3]));
  });

  it("holds messages until the comm has a listener, then delivers them in order", () => {
    const { comms, opened } = hub();
    comms.receive(open("w1"));
    comms.receive(message("w1", update({ value: 1 })));
    comms.receive(message("w1", update({ value: 2 })));

    const delivered = received(opened[0].comm);

    expect(delivered.map((m) => m.content.data)).toEqual([update({ value: 1 }), update({ value: 2 })]);
  });

  it("ignores messages for a comm it does not know", () => {
    const { comms } = hub();

    expect(() => comms.receive(message("nobody", update({ value: 1 })))).not.toThrow();
    expect(() => comms.receive(close("nobody"))).not.toThrow();
  });

  it("tells the comm when the kernel closes it, and forgets it", () => {
    const { comms, opened } = hub();
    comms.receive(open("w1"));
    const delivered = received(opened[0].comm);
    const closed = vi.fn();
    opened[0].comm.on_close(closed);

    comms.receive(close("w1"));
    comms.receive(message("w1", update({ value: 1 })));

    expect(closed).toHaveBeenCalledOnce();
    expect(delivered).toEqual([]);
  });

  it("survives a listener that throws or rejects", () => {
    const { comms, opened } = hub();
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    comms.receive(open("w1"));
    comms.receive(open("w2"));
    opened[0].comm.on_msg(() => {
      throw new Error("broken widget");
    });
    opened[1].comm.on_msg(() => Promise.reject(new Error("broken widget")));

    expect(() => comms.receive(message("w1", update({})))).not.toThrow();
    expect(() => comms.receive(message("w2", update({})))).not.toThrow();
    warn.mockRestore();
  });
});

describe("before the widget library has loaded", () => {
  it("asks for it when the first widget opens, and replays what arrived meanwhile", () => {
    const { comms, opened, wanted, listen } = hub({ listening: false });

    comms.receive(open("w1", WIDGET_TARGET, { value: 0 }));
    comms.receive(message("w1", update({ value: 5 })));
    comms.receive(message("stranger", update({ value: 9 })));
    expect(wanted).toHaveBeenCalledOnce();
    expect(opened).toEqual([]);

    listen();

    expect(opened.map((entry) => entry.comm.comm_id)).toEqual(["w1"]);
    expect(received(opened[0].comm).map((m) => m.content.data)).toEqual([update({ value: 5 })]);
  });

  it("does not ask for it on account of comms that are not widgets", () => {
    const { comms, wanted } = hub({ listening: false });

    comms.receive(open("x1", "some.other.target"));

    expect(wanted).not.toHaveBeenCalled();
  });
});

describe("catching up after connecting late", () => {
  it("opens the widgets it did not know, each in its current state", () => {
    const { comms, opened } = hub();

    comms.catchUp([open("w1", WIDGET_TARGET, { value: 7 }), open("w2", WIDGET_TARGET, { value: 8 })]);

    expect(opened.map((entry) => entry.comm.comm_id)).toEqual(["w1", "w2"]);
    expect(opened[0].message.content.data).toMatchObject({ state: { value: 7 } });
  });

  it("brings a widget it already has up to date instead of opening it again", () => {
    const { comms, opened } = hub();
    comms.receive(open("w1", WIDGET_TARGET, { value: 1 }));
    const delivered = received(opened[0].comm);

    comms.catchUp([open("w1", WIDGET_TARGET, { value: 5 })]);

    expect(opened).toHaveLength(1);
    expect(delivered.map((m) => m.content.data)).toEqual([update({ value: 5 })]);
  });

  it("closes the widgets that are no longer open in the kernel", () => {
    const { comms, opened } = hub();
    comms.receive(open("w1"));
    comms.receive(open("w2"));
    const closed = vi.fn();
    opened[0].comm.on_close(closed);

    comms.catchUp([open("w2")]);

    expect(closed).toHaveBeenCalledOnce();
    expect(opened[0].comm.send(update({ value: 1 }))).toBe("");
    expect(opened[1].comm.send(update({ value: 1 }))).not.toBe("");
  });

  it("before the widget library has loaded: asks for it, and opens each widget once", () => {
    const { comms, opened, wanted, listen } = hub({ listening: false });
    comms.receive(open("w1", WIDGET_TARGET, { value: 1 }));

    comms.catchUp([open("w1", WIDGET_TARGET, { value: 1 }), open("w2", WIDGET_TARGET, { value: 2 })]);
    listen();

    expect(wanted).toHaveBeenCalled();
    expect(opened.map((entry) => entry.comm.comm_id)).toEqual(["w1", "w2"]);
  });

  it("with no widgets open, asks for nothing", () => {
    const { comms, opened, wanted } = hub({ listening: false });

    comms.catchUp([]);

    expect(wanted).not.toHaveBeenCalled();
    expect(opened).toEqual([]);
  });
});

describe("sending", () => {
  it("sends a comm's messages with its id, buffers as base64", () => {
    const { comms, sent } = hub();
    const comm = comms.attach(WIDGET_TARGET, "w1");

    comm.send({ method: "custom", content: { event: "click" } }, {}, {}, [new Uint8Array([1, 2, 3])]);

    expect(sent).toEqual([
      {
        msgType: "comm_msg",
        content: { comm_id: "w1", data: { method: "custom", content: { event: "click" } } },
        buffers: ["AQID"],
      },
    ]);
  });

  it("opens a comm from this side with its target", () => {
    const { comms, sent } = hub();

    comms.attach("jupyter.widget.control", "c1").open({});

    expect(sent[0]).toMatchObject({
      msgType: "comm_open",
      content: { comm_id: "c1", target_name: "jupyter.widget.control" },
    });
  });

  it("gives every message an id of its own", () => {
    const { comms } = hub();
    const comm = comms.attach(WIDGET_TARGET, "w1");

    const ids = [
      comm.send(update({ value: 1 })),
      comm.send(update({ value: 2 })),
      comm.send({ method: "request_state" }),
    ];

    expect(new Set(ids).size).toBe(3);
    expect(ids).not.toContain("");
  });

  it("sends nothing on a comm that was closed, from either side", () => {
    const { comms, sent, opened } = hub();
    comms.receive(open("w1"));
    comms.receive(close("w1"));
    const ours = comms.attach(WIDGET_TARGET, "w2");
    ours.close();
    sent.length = 0;

    expect(opened[0].comm.send(update({ value: 1 }))).toBe("");
    expect(ours.send(update({ value: 1 }))).toBe("");
    expect(sent).toEqual([]);
  });
});

describe("echoes of this tab's own updates", () => {
  function sliderComm() {
    const { comms } = hub();
    const comm = comms.attach(WIDGET_TARGET, "w1");
    const delivered = received(comm);
    return { comms, comm, delivered };
  }

  it("come back marked with the id of the update they answer", () => {
    const { comms, comm, delivered } = sliderComm();
    const first = comm.send(update({ value: 1 }));
    const second = comm.send(update({ value: 2 }));

    comms.receive(message("w1", echo({ value: 1 })));
    comms.receive(message("w1", echo({ value: 2 })));

    expect(delivered.map((m) => m.parent_header.msg_id)).toEqual([first, second]);
  });

  it("match on the values that are echoed, which may be only some of those sent", () => {
    const { comms, comm, delivered } = sliderComm();
    const id = comm.send(update({ value: 4, outputs: [] }));

    comms.receive(message("w1", echo({ value: 4 })));

    expect(delivered[0].parent_header.msg_id).toBe(id);
  });

  it("leave an echo of someone else's change unmarked", () => {
    const { comms, comm, delivered } = sliderComm();
    comm.send(update({ value: 1 }));

    comms.receive(message("w1", echo({ value: 7 })));
    comms.receive(message("w1", update({ value: 8 })));

    expect(delivered.map((m) => m.parent_header.msg_id)).toEqual(["", ""]);
  });

  it("release the sender when the echo arrives", () => {
    const { comms, comm } = sliderComm();
    const status = vi.fn();
    comm.send(update({ value: 1 }), { iopub: { status } });
    expect(status).not.toHaveBeenCalled();

    comms.receive(message("w1", echo({ value: 1 })));

    expect(status).toHaveBeenCalledExactlyOnceWith({ content: { execution_state: "idle" } });
  });

  it("release earlier updates too when a later one is echoed", () => {
    const { comms, comm } = sliderComm();
    const first = vi.fn();
    const second = vi.fn();
    comm.send(update({ description: "never echoed" }), { iopub: { status: first } });
    comm.send(update({ value: 2 }), { iopub: { status: second } });

    comms.receive(message("w1", echo({ value: 2 })));

    expect(first).toHaveBeenCalledOnce();
    expect(second).toHaveBeenCalledOnce();
  });

  it("release the sender after a while if the kernel never echoes, and only once", () => {
    const { comms, comm, delivered } = sliderComm();
    const status = vi.fn();
    const id = comm.send(update({ value: 1 }), { iopub: { status } });

    vi.advanceTimersByTime(5000);
    expect(status).toHaveBeenCalledOnce();

    // A late echo is still recognised, and does not release a second time.
    comms.receive(message("w1", echo({ value: 1 })));
    expect(delivered[0].parent_header.msg_id).toBe(id);
    expect(status).toHaveBeenCalledOnce();
  });

  it("do not hold up messages that are not updates", () => {
    const { comm } = sliderComm();
    const status = vi.fn();

    comm.send({ method: "custom", content: {} }, { iopub: { status } });
    vi.advanceTimersByTime(5000);

    expect(status).not.toHaveBeenCalled();
  });
});

describe("when the kernel restarts", () => {
  it("closes every comm, silences it and releases anyone waiting for an echo", () => {
    const { comms, sent, opened } = hub();
    comms.receive(open("w1"));
    const comm = opened[0].comm;
    const delivered = received(comm);
    const closed = vi.fn();
    comm.on_close(closed);
    const status = vi.fn();
    comm.send(update({ value: 1 }), { iopub: { status } });
    sent.length = 0;

    comms.reset();
    comms.receive(message("w1", update({ value: 2 })));

    expect(closed).toHaveBeenCalledOnce();
    expect(status).toHaveBeenCalledOnce();
    expect(delivered).toEqual([]);
    expect(comm.send(update({ value: 3 }))).toBe("");
    expect(sent).toEqual([]);
  });

  it("keeps listening for the widgets of the new kernel", () => {
    const { comms, opened } = hub();

    comms.reset();
    comms.receive(open("w9"));

    expect(opened.map((entry) => entry.comm.comm_id)).toEqual(["w9"]);
  });
});
