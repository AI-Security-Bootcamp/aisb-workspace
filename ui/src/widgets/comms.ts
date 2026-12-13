// Jupyter "comms" over our WebSocket: the channel each widget uses to keep its
// model in the kernel and its view in the browser in step.
//
// The server relays comm messages unchanged (see docs/PROTOCOL.md, "Widgets").
// `CommHub` gives every comm an object with the interface the ipywidgets
// library expects, and fills in two things that a direct Jupyter connection
// would provide and the relay does not:
//
// - the parent of an echo. When the browser changes a value, the kernel echoes
//   it back, and the library drops echoes of its own changes that are older
//   than what the participant has done since. It recognises them by the id of
//   the message they answer; here that id is worked out from what was sent.
// - "the kernel is done with your message", which the library waits for before
//   sending the next change, so that dragging a slider does not queue up a
//   hundred updates. The echo is taken as that signal.
//
// This file has no dependency on the widget library, so it is part of the page
// from the start and the library can be loaded when the first widget appears.

import { base64ToBytes, bytesToBase64 } from "./buffers";

/** The comm target of ipywidgets models. */
export const WIDGET_TARGET = "jupyter.widget";

/** If the kernel has not echoed an update after this long, stop waiting for it before sending more. */
const ECHO_TIMEOUT_MS = 1000;
/** Updates remembered for matching late echoes. */
const REMEMBERED_UPDATES = 30;
/** Messages kept for a widget library that has not loaded yet; beyond this they are dropped. */
const BACKLOG_LIMIT = 5000;

export type CommMessageType = "comm_open" | "comm_msg" | "comm_close";

/** A comm message as the server relays it, in either direction. */
export interface CommContent {
  comm_id: string;
  target_name?: string;
  data?: unknown;
}

export interface CommEventFields {
  msg_type: CommMessageType;
  content: CommContent;
  metadata?: Record<string, unknown>;
  /** Base64. */
  buffers?: string[];
}

/** What a comm's listeners receive: laid out like the Jupyter message the widget library reads. */
export interface CommMessage {
  header: { msg_type: CommMessageType };
  /** For an echo of this tab's own update: the id `send` returned for it. Otherwise empty. */
  parent_header: { msg_id: string };
  content: CommContent;
  metadata: Record<string, unknown>;
  buffers: DataView[];
}

/** The part of Jupyter's callbacks that the comm layer serves. */
export interface CommCallbacks {
  iopub?: { status?(message: { content: { execution_state: "idle" } }): void };
}

export type Buffers = (ArrayBuffer | ArrayBufferView)[];
type Transmit = (msgType: CommMessageType, content: CommContent, buffers: string[]) => void;
type Listener = (message: CommMessage) => unknown;

interface SentUpdate {
  id: string;
  state: Record<string, unknown>;
  timer: ReturnType<typeof setTimeout>;
  /** Tell the sender the kernel has dealt with the update. Safe to call twice. */
  acknowledge(): void;
}

/**
 * One comm. Its shape (`comm_id`, `on_msg`, `send`, …) is the "classic comm"
 * interface of `@jupyter-widgets/base`.
 */
export class Comm {
  private messageListener: Listener | null = null;
  private closeListener: Listener | null = null;
  /** Messages that arrived before anyone listened; null once someone does, or the comm is given up. */
  private early: CommMessage[] | null = [];
  private sentUpdates: SentUpdate[] = [];
  private closed = false;

  constructor(
    readonly comm_id: string,
    readonly target_name: string,
    private readonly transmit: Transmit,
    private readonly nextMessageId: () => string,
  ) {}

  // ---- towards the kernel ----

  open(data?: unknown, _callbacks?: CommCallbacks, _metadata?: unknown, buffers?: Buffers): string {
    return this.transmitMessage("comm_open", { comm_id: this.comm_id, target_name: this.target_name, data }, buffers);
  }

  send(data: unknown, callbacks?: CommCallbacks, _metadata?: unknown, buffers?: Buffers): string {
    const id = this.transmitMessage("comm_msg", { comm_id: this.comm_id, data }, buffers);
    const update = asUpdate(data, "update");
    if (update !== null && id !== "") this.expectEcho(id, update, callbacks);
    return id;
  }

  close(data?: unknown, _callbacks?: CommCallbacks, _metadata?: unknown, buffers?: Buffers): string {
    const id = this.transmitMessage("comm_close", { comm_id: this.comm_id, data }, buffers);
    this.giveUp();
    return id;
  }

  // ---- from the kernel ----

  on_msg(listener: Listener): void {
    this.messageListener = listener;
    // The library creates a model asynchronously; what the kernel sent in the meantime is delivered now.
    const early = this.early ?? [];
    this.early = null;
    for (const message of early) this.deliver(message);
  }

  on_close(listener: Listener): void {
    this.closeListener = listener;
  }

  /** A message from the kernel for this comm. */
  receive(event: CommEventFields): void {
    if (this.closed) return;
    const message = asMessage(event, this.parentOf(event));
    if (event.msg_type === "comm_close") {
      this.giveUp();
      callSafely(this.closeListener, message);
    } else if (this.messageListener === null) {
      this.early?.push(message);
    } else {
      this.deliver(message);
    }
  }

  /** Stop: nothing more is sent or delivered (the kernel is gone, or nobody can use this comm). */
  giveUp(): void {
    this.closed = true;
    this.early = null;
    for (const update of this.sentUpdates) update.acknowledge();
    this.sentUpdates = [];
  }

  // ---- internals ----

  private transmitMessage(msgType: CommMessageType, content: CommContent, buffers: Buffers = []): string {
    if (this.closed) return "";
    this.transmit(msgType, content, buffers.map(bytesToBase64));
    return this.nextMessageId();
  }

  private deliver(message: CommMessage): void {
    callSafely(this.messageListener, message);
  }

  /** Remember an update so its echo can be recognised, and release the sender once the echo is in. */
  private expectEcho(id: string, state: Record<string, unknown>, callbacks?: CommCallbacks): void {
    let acknowledged = false;
    const acknowledge = () => {
      if (acknowledged) return;
      acknowledged = true;
      clearTimeout(timer);
      callbacks?.iopub?.status?.({ content: { execution_state: "idle" } });
    };
    // Not every update is echoed (a kernel can switch echoes off, and some values are never echoed).
    const timer = setTimeout(acknowledge, ECHO_TIMEOUT_MS);
    this.sentUpdates.push({ id, state, timer, acknowledge });
    if (this.sentUpdates.length > REMEMBERED_UPDATES) this.sentUpdates.shift()?.acknowledge();
  }

  /** The id of this tab's update that an incoming echo answers; "" for any other message. */
  private parentOf(event: CommEventFields): string {
    const echo = asUpdate(event.content.data, "echo_update");
    if (echo === null) return "";
    const index = this.sentUpdates.findIndex((sent) => isEchoOf(echo, sent.state));
    if (index < 0) return ""; // another tab's change
    // The kernel answers in order, so updates sent before this one will get no echo any more.
    const answered = this.sentUpdates.splice(0, index + 1);
    for (const update of answered) update.acknowledge();
    return answered[index].id;
  }
}

/**
 * All comms of the page. Hand it every `comm` event; a widget manager listens
 * for the comms the kernel opens. Until one listens, widget messages are kept.
 */
export class CommHub {
  private readonly comms = new Map<string, Comm>();
  private opened: ((comm: Comm, message: CommMessage) => void) | null = null;
  private backlog: CommEventFields[] = [];
  private readonly awaited = new Set<string>();
  private messageCount = 0;

  /**
   * @param transmit sends a comm message to the kernel.
   * @param onWidgetWithoutListener called when the kernel opens a widget and nothing listens yet:
   *   the moment to load the widget library.
   */
  constructor(
    private readonly transmit: Transmit,
    private readonly onWidgetWithoutListener: () => void = () => undefined,
  ) {}

  /** A `comm` event from the server. Never throws: nothing a kernel sends may break the page. */
  receive(event: CommEventFields): void {
    const id = event.content.comm_id;
    if (this.opened === null) {
      this.keepForLater(event);
    } else if (event.msg_type === "comm_open") {
      if (event.content.target_name !== WIDGET_TARGET) return; // some other use of comms: not ours to handle
      const comm = this.attach(WIDGET_TARGET, id);
      try {
        this.opened(comm, asMessage(event, ""));
      } catch (error) {
        console.warn("Could not open a widget comm", error);
      }
    } else {
      this.comms.get(id)?.receive(event);
      if (event.msg_type === "comm_close") this.comms.delete(id);
    }
  }

  /**
   * Catch up with the kernel after connecting. `openWidgets` is the server's list of every open
   * widget, each as the `comm_open` message that creates it in its current state. Widgets not
   * known here are opened from it; known ones are brought up to date (after a lost connection
   * they may have missed changes); and comms that are no longer in the list are closed.
   */
  catchUp(openWidgets: CommEventFields[]): void {
    const open = new Set(openWidgets.map((event) => event.content.comm_id));
    for (const [id, comm] of [...this.comms]) {
      if (open.has(id)) continue;
      comm.receive({ msg_type: "comm_close", content: { comm_id: id } });
      this.comms.delete(id);
    }
    for (const event of openWidgets) {
      const id = event.content.comm_id;
      const known = this.comms.get(id);
      if (known !== undefined) known.receive(asUpdateOfState(event));
      else if (!this.awaited.has(id)) this.receive(event);
    }
  }

  /** Start handling the comms the kernel opens, beginning with those opened before now. */
  listen(opened: (comm: Comm, message: CommMessage) => void): void {
    this.opened = opened;
    const backlog = this.backlog;
    this.backlog = [];
    this.awaited.clear();
    for (const event of backlog) this.receive(event);
  }

  /** A comm object for `id`: for a comm that exists in the kernel, or one this side is about to open. */
  attach(targetName: string, id: string = this.newId("comm")): Comm {
    const comm = new Comm(id, targetName, this.transmit, () => this.newId("msg"));
    this.comms.get(id)?.giveUp();
    this.comms.set(id, comm);
    return comm;
  }

  /** The kernel restarted: every comm is dead, and each is told so, as if the kernel had closed it. */
  reset(): void {
    for (const [id, comm] of this.comms) comm.receive({ msg_type: "comm_close", content: { comm_id: id } });
    this.comms.clear();
    this.backlog = [];
    this.awaited.clear();
  }

  private keepForLater(event: CommEventFields): void {
    const id = event.content.comm_id;
    const opensWidget = event.msg_type === "comm_open" && event.content.target_name === WIDGET_TARGET;
    if (!opensWidget && !this.awaited.has(id)) return;
    if (this.backlog.length >= BACKLOG_LIMIT) return; // the library never came; a reload starts afresh
    this.awaited.add(id);
    this.backlog.push(event);
    if (opensWidget) this.onWidgetWithoutListener();
  }

  private newId(kind: string): string {
    this.messageCount += 1;
    return `${kind}-${Date.now().toString(36)}-${this.messageCount}`;
  }
}

// ---- helpers ----

function asMessage(event: CommEventFields, parentId: string): CommMessage {
  return {
    header: { msg_type: event.msg_type },
    parent_header: { msg_id: parentId },
    content: event.content,
    metadata: event.metadata ?? {},
    buffers: (event.buffers ?? []).map(base64ToBytes),
  };
}

/** The state carried by a `comm_open` message, as the update message that sets it on an existing widget. */
function asUpdateOfState(open: CommEventFields): CommEventFields {
  const data = (open.content.data ?? {}) as { state?: unknown; buffer_paths?: unknown };
  const update = { method: "update", state: data.state ?? {}, buffer_paths: data.buffer_paths ?? [] };
  return { msg_type: "comm_msg", content: { comm_id: open.content.comm_id, data: update }, buffers: open.buffers };
}

/** The `state` of a widget message with the given method, or null if `data` is not one. */
function asUpdate(data: unknown, method: "update" | "echo_update"): Record<string, unknown> | null {
  if (typeof data !== "object" || data === null) return null;
  const message = data as { method?: unknown; state?: unknown };
  if (message.method !== method || typeof message.state !== "object" || message.state === null) return null;
  return message.state as Record<string, unknown>;
}

/** An echo repeats (some of) the values that were sent. */
function isEchoOf(echo: Record<string, unknown>, sent: Record<string, unknown>): boolean {
  const names = Object.keys(echo);
  return (
    names.length > 0 && names.every((name) => name in sent && JSON.stringify(sent[name]) === JSON.stringify(echo[name]))
  );
}

/** Call a listener of the widget library; neither an exception nor a rejected promise may get out. */
function callSafely(listener: Listener | null, message: CommMessage): void {
  if (listener === null) return;
  try {
    const result = listener(message);
    if (result instanceof Promise)
      result.catch((error: unknown) => console.warn("A widget could not handle a message", error));
  } catch (error) {
    console.warn("A widget could not handle a message", error);
  }
}
