// The lab as the interface uses it: its current state, and everything the
// participant can do to it.
//
// `Workspace` joins the connection to the store. Typing is shown at once and
// sent a moment later, so a burst of keystrokes is one message; every other
// operation first sends whatever typing is still waiting, so the server always
// acts on what is on screen.

import { clockSkew } from "./clock";
import { Connection, OperationError, serverUrl } from "./connection";
import type {
  CellType,
  CompletionReply,
  FieldValue,
  FileContent,
  InspectReply,
  LocateReply,
  OperationName,
  Operations,
  ServerEvent,
} from "./protocol";
import { type Action, type CellState, initialState, reduce, type WorkspaceState } from "./store";
import { CommHub } from "./widgets/comms";
import { connectWidgets, widgetManager } from "./widgets/lazy";

/** How long to wait after the last keystroke before sending an edit. */
const TYPING_DELAY_MS = 250;

/** An edit waiting to be sent: a cell's source (`field: null`) or one of its form fields. */
interface PendingEdit {
  id: string;
  field: string | null;
  timer: number;
}

const editKey = (id: string, field: string | null) => (field === null ? id : `${id}\n${field}`);

export class Workspace {
  private state = initialState;
  private readonly listeners = new Set<() => void>();
  private readonly connection: Connection;
  private readonly pendingEdits = new Map<string, PendingEdit>();
  /** Edits sent and not yet answered, counted per source or field. */
  private readonly unanswered = new Map<string, number>();
  /** Counts connections, so an answer that belongs to an earlier one can be told apart. */
  private connectionNumber = 0;

  /** The comms of the kernel's widgets (ipywidgets); the widget library itself loads when one appears. */
  private readonly comms: CommHub;

  constructor() {
    this.connection = new Connection(
      (event) => this.receive(event),
      (status) => this.dispatch({ type: "connection", status }),
    );
    this.comms = new CommHub(
      (msgType, content, buffers) => void this.connection.send("comm", { msg_type: msgType, content, buffers }),
      () => void widgetManager(),
    );
    connectWidgets(this.comms);
  }

  // ---- state, for React's useSyncExternalStore ----

  readonly getState = (): WorkspaceState => this.state;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  // ---- editing ----

  editSource(id: string, source: string): void {
    // A form field changed just before must reach the server first: both rewrite the source.
    this.flushWhere((edit) => edit.id === id && edit.field !== null);
    this.dispatch({ type: "local_source", id, source });
    this.schedule(id, null, TYPING_DELAY_MS);
  }

  /** Change a form field. Text is sent after a pause in typing; choices are sent at once. */
  setFormField(id: string, name: string, value: FieldValue, timing: "typing" | "now" = "now"): void {
    this.flushWhere((edit) => edit.id === id && edit.field === null);
    this.dispatch({ type: "local_field", id, name, value });
    this.schedule(id, name, timing === "typing" ? TYPING_DELAY_MS : 0);
  }

  /** Send every edit that is still waiting for a pause in typing. */
  flushEdits(): void {
    this.flushWhere(() => true);
  }

  /** Add a cell below `after`, or at the top if `after` is null. Resolves to the new cell's id. */
  async insertCell(cellType: CellType, after: string | null): Promise<string | null> {
    const reply = await this.perform("insert_cell", { source: "", cell_type: cellType, after: after ?? "" });
    return reply?.id ?? null;
  }

  async deleteCell(id: string): Promise<void> {
    if (await this.perform("delete_cell", { id })) {
      this.dispatch({ type: "notice", notice: { kind: "cell_deleted" } });
    }
  }

  moveCell(id: string, offset: number): void {
    void this.perform("move_cell", { id, offset });
  }

  undo(): void {
    void this.perform("undo", {});
  }

  redo(): void {
    void this.perform("redo", {});
  }

  // ---- running ----

  run(ids: string[]): void {
    void this.perform("run", { ids });
  }

  /** Run the cells above `id` that have not run or have changed since; not the cell itself. */
  runAbove(id: string): void {
    void this.perform("run_above", { id });
  }

  runAll(): void {
    void this.perform("run_all", {});
  }

  interrupt(): void {
    void this.perform("interrupt", {});
  }

  restart(): void {
    void this.perform("restart", {});
  }

  answerInput(value: string): void {
    this.dispatch({ type: "input_answered" });
    void this.perform("input_reply", { value });
  }

  // ---- the assistant ----

  /** Send a message to the assistant. `focused` is the cell the participant is asking about, if any. */
  chat(text: string, focused: string | null): void {
    void this.perform("chat", focused === null ? { text } : { text, focused });
  }

  /** Stop the assistant's current turn. */
  interruptAssistant(): void {
    void this.perform("assistant_interrupt", {});
  }

  /** Forget the conversation with the assistant. */
  resetAssistant(): void {
    void this.perform("assistant_reset", {});
  }

  /** Keep the assistant's unreviewed edit to a cell, or go back to the version before it. */
  resolveReview(id: string, keep: boolean): void {
    void this.perform("resolve_review", { id, keep });
  }

  keepAllReviews(): void {
    void this.perform("keep_all_reviews", {});
  }

  /** Put an exercise cell back to how it was handed out. Undo brings the participant's version back. */
  resetCell(id: string): void {
    void this.perform("reset_cell", { id });
  }

  // ---- reference solutions ----

  async getSolution(id: string): Promise<string | null> {
    return (await this.perform("get_solution", { id }))?.source ?? null;
  }

  /** Put the reference solution into the cell. Resolves to whether the server did. */
  async applySolution(id: string): Promise<boolean> {
    return (await this.perform("apply_solution", { id })) !== null;
  }

  // ---- editor help and files ----

  /** Completions from the live kernel; null if it cannot answer now. */
  complete(code: string, cursor: number): Promise<CompletionReply | null> {
    return this.connection.request("complete", { code, cursor }).catch(() => null);
  }

  inspect(code: string, cursor: number): Promise<InspectReply | null> {
    return this.connection.request("inspect", { code, cursor }).catch(() => null);
  }

  /** Where the name under the cursor is defined; `{}` if that is not in a file, null if the server cannot say now. */
  locate(code: string, cursor: number): Promise<LocateReply | null> {
    return this.connection.request("locate", { code, cursor }).catch(() => null);
  }

  /** Rejects with the server's explanation if the file cannot be shown. */
  readFile(path: string): Promise<FileContent> {
    return this.connection.request("read_file", { path });
  }

  dismissNotice(): void {
    this.dispatch({ type: "notice", notice: null });
  }

  // ---- internals ----

  private receive(event: ServerEvent): void {
    if (event.type === "comm") {
      // Widget traffic can be dozens of messages a second: it goes to the widgets, not through the page's state.
      this.comms.receive(event);
      return;
    }
    this.dispatch({ type: "server", event, at: Date.now() });
    if (event.type === "init") {
      this.resendUnconfirmedEdits();
      void this.catchUpOnWidgets();
      void this.compareClocks();
    } else if (event.type === "kernel" && event.status === "restarting") {
      this.comms.reset(); // the widgets died with the kernel
    }
  }

  /** Widgets made before this tab connected (or while it was disconnected): the server knows them all. */
  private async catchUpOnWidgets(): Promise<void> {
    const connection = this.connectionNumber;
    const reply = await this.connection.request("open_widgets", {}).catch(() => null);
    // A reply that took so long that the connection was made anew is out of date.
    if (reply !== null && connection === this.connectionNumber) this.comms.catchUp(reply.widgets);
  }

  /**
   * Find out how far this browser's clock is from the server's, so that a run
   * which began before the page loaded shows the right time. The server's time
   * is on every HTTP response it sends.
   */
  private async compareClocks(): Promise<void> {
    const asked = Date.now();
    const response = await fetch(serverUrl("."), { method: "HEAD", cache: "no-store" }).catch(() => null);
    const skew = clockSkew(asked, Date.now(), response?.headers.get("Date") ?? null);
    if (skew !== null) this.dispatch({ type: "clock", skew, at: Date.now() });
  }

  private dispatch(action: Action): void {
    this.state = reduce(this.state, action);
    for (const listener of this.listeners) listener();
  }

  private cell(id: string): CellState | undefined {
    return this.state.cells.find((cell) => cell.id === id);
  }

  /**
   * Carry out an operation on what is on screen: waiting edits go first.
   * Resolves to the reply, or to null if the server refused (the participant is told why).
   */
  private async perform<Name extends OperationName>(
    op: Name,
    fields: Operations[Name]["fields"],
  ): Promise<Operations[Name]["reply"] | null> {
    this.flushEdits();
    try {
      return await this.connection.request(op, fields);
    } catch (error) {
      this.report(error);
      return null;
    }
  }

  private report(error: unknown): void {
    const message = error instanceof Error ? error.message : String(error);
    this.dispatch({ type: "notice", notice: { kind: "error", message } });
  }

  private flushWhere(matches: (edit: PendingEdit) => boolean): void {
    for (const [key, edit] of [...this.pendingEdits]) {
      if (!matches(edit)) continue;
      window.clearTimeout(edit.timer);
      this.pendingEdits.delete(key);
      this.transmit(edit.id, edit.field);
    }
  }

  private schedule(id: string, field: string | null, delay: number): void {
    const key = editKey(id, field);
    window.clearTimeout(this.pendingEdits.get(key)?.timer);
    if (delay === 0) {
      this.pendingEdits.delete(key);
      this.transmit(id, field);
      return;
    }
    const timer = window.setTimeout(() => {
      this.pendingEdits.delete(key);
      this.transmit(id, field);
    }, delay);
    this.pendingEdits.set(key, { id, field, timer });
  }

  /** Send the current value of an unconfirmed edit, and mark it confirmed once the server has answered. */
  private transmit(id: string, field: string | null): void {
    const cell = this.cell(id);
    // Without a connection the edit stays unconfirmed, and is sent when the connection is back.
    if (cell === undefined || !this.connection.isOpen) return;

    let request: Promise<unknown>;
    if (field === null) {
      if (!cell.unconfirmedSource) return; // someone else's edit replaced it
      request = this.connection.request("set_source", { id, source: cell.source });
    } else {
      if (!(field in cell.unconfirmedFields)) return;
      request = this.connection.request("set_form_field", { id, name: field, value: cell.unconfirmedFields[field] });
    }

    const key = editKey(id, field);
    const sentOn = this.connectionNumber;
    this.unanswered.set(key, (this.unanswered.get(key) ?? 0) + 1);
    const answered = () => {
      if (sentOn !== this.connectionNumber) return; // the connection dropped; the edit was sent again
      const left = (this.unanswered.get(key) ?? 1) - 1;
      this.unanswered.set(key, left);
      // The server's echoes of an edit arrive before its answer, so from here on
      // what the server sends for this cell is at least as new as what was typed.
      if (left === 0 && !this.pendingEdits.has(key)) this.dispatch({ type: "confirmed", id, field });
    };
    request.then(answered, (error: unknown) => {
      // Not answered if the connection dropped: the edit stays unconfirmed and is sent again.
      if (error instanceof OperationError && error.code === "disconnected") return;
      this.report(error);
      answered();
    });
  }

  /** After a reconnect: edits that never got through are sent again (the store kept only those still valid). */
  private resendUnconfirmedEdits(): void {
    for (const edit of this.pendingEdits.values()) window.clearTimeout(edit.timer);
    this.pendingEdits.clear();
    this.unanswered.clear();
    this.connectionNumber += 1;
    for (const cell of this.state.cells) {
      if (cell.unconfirmedSource) this.transmit(cell.id, null);
      for (const name of Object.keys(cell.unconfirmedFields)) this.transmit(cell.id, name);
    }
  }
}
