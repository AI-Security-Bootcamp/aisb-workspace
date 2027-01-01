// The lab as the interface uses it: its current state, and everything the
// participant can do to it.
//
// `Workspace` joins the connection to the store. Typing is shown at once and
// sent a moment later, so a burst of keystrokes is one message (editSync.ts
// holds those rules); every other operation first sends whatever typing is
// still waiting, so the server always acts on what is on screen.

import { clockSkew } from "./clock";
import { Connection, OperationError, serverUrl } from "./connection";
import { EditSync, type EditTarget } from "./editSync";
import { relayedAddressesWork } from "./ports/check";
import { toCharacterOffset, toUnitOffset } from "./editor/offsets";
import type {
  AssistantModel,
  CellType,
  CompletionReply,
  CopiedLab,
  Effort,
  FieldValue,
  FileContent,
  FileUnchanged,
  FileLinks,
  InspectReply,
  LabEntry,
  LabUpdateChanges,
  LocateReply,
  OperationName,
  Operations,
  ServerEvent,
  SignatureReply,
} from "./protocol";
import {
  type Action,
  type CellState,
  hasUnsentEdits,
  initialState,
  isAnotherLab,
  reduce,
  type WorkspaceState,
} from "./store";
import { CommHub } from "./widgets/comms";
import { connectWidgets, widgetManager } from "./widgets/lazy";

/** Where the browser keeps the name its person gave, for the next time it connects. */
const NAME_KEY = "aisb-workspace.name";

/** How long to wait after the last keystroke before sending an edit. */
const TYPING_DELAY_MS = 250;

export class Workspace {
  private state = initialState;
  private readonly listeners = new Set<() => void>();
  private readonly connection: Connection;
  /** Sends what is typed, a moment after it was typed. */
  private readonly edits: EditSync;
  /** Counts connections, so an answer that belongs to an earlier one can be told apart. */
  private connectionNumber = 0;
  /** Whether this browser opens relayed port addresses is asked once, when first connected. */
  private relayChecked = false;
  private models: Promise<AssistantModel[]> | null = null;

  /** The comms of the kernel's widgets (ipywidgets); the widget library itself loads when one appears. */
  private readonly comms: CommHub;

  constructor() {
    this.connection = new Connection(
      (event) => this.receive(event),
      (status) => {
        this.dispatch({ type: "connection", status });
        if (status === "open") this.checkRelayedAddresses();
      },
      () => (this.state.labOpen ? this.state.path : null),
    );
    this.edits = new EditSync({
      isConnected: () => this.connection.isOpen,
      unconfirmedValue: (id, field) => {
        const cell = this.cell(id);
        if (cell === undefined) return undefined;
        if (field === null) return cell.unconfirmedSource ? cell.source : undefined;
        return cell.unconfirmedFields[field];
      },
      send: (id, field, value) => {
        if (field !== null) return this.connection.request("set_form_field", { id, name: field, value });
        const source = String(value);
        // The text this edit was made from, so the server can merge it with edits that crossed it.
        const base = this.cell(id)?.serverSource;
        this.dispatch({ type: "source_sent", id, source });
        return this.connection.request("set_source", { id, source, base });
      },
      confirmed: (id, field) => this.dispatch({ type: "confirmed", id, field }),
      failed: (error) => this.report(error),
    });
    this.comms = new CommHub(
      (msgType, content, buffers) => void this.connection.send("comm", { msg_type: msgType, content, buffers }),
      () => void widgetManager(),
    );
    connectWidgets(this.comms);
    // Edits not yet sent live only in this tab: reloading or closing it would lose them,
    // typically while the connection is down. The browser asks first.
    window.addEventListener("beforeunload", (event) => {
      if (!hasUnsentEdits(this.state)) return;
      event.preventDefault();
      event.returnValue = ""; // what older browsers look at instead
    });
  }

  private checkRelayedAddresses(): void {
    if (this.relayChecked) return;
    this.relayChecked = true;
    void relayedAddressesWork().then((work) => {
      if (work === false) this.dispatch({ type: "relayed_addresses_fail" });
    });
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
    this.edits.flush((edit) => edit.id === id && edit.field !== null);
    this.dispatch({ type: "local_source", id, source });
    this.edits.schedule(id, null, TYPING_DELAY_MS);
  }

  /** Change a form field. Text is sent after a pause in typing; choices are sent at once. */
  setFormField(id: string, name: string, value: FieldValue, timing: "typing" | "now" = "now"): void {
    // The cell's source edits go first: both rewrite the source. One may be waiting for an answer.
    const sourceSent = this.edits.flush((edit) => edit.id === id && edit.field === null);
    this.dispatch({ type: "local_field", id, name, value });
    void sourceSent.then(() => this.edits.schedule(id, name, timing === "typing" ? TYPING_DELAY_MS : 0));
  }

  /** Send every edit that is still waiting for a pause in typing; resolves once all are sent. */
  flushEdits(): Promise<void> {
    return this.edits.flush();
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

  /**
   * Answer the `input()` call that is waiting. Resolves to whether the answer
   * got through: only then is the question closed (the server also tells every tab).
   */
  async answerInput(value: string): Promise<boolean> {
    const sent = (await this.perform("input_reply", { value })) !== null;
    if (sent) this.dispatch({ type: "input_answered" });
    return sent;
  }

  // ---- the assistant ----

  /**
   * Send a message to the assistant. `focused` is the cell the participant is
   * asking about, if any. Resolves to whether the server took the message, so
   * that the box it was written in knows whether to keep it.
   */
  async chat(text: string, focused: string | null): Promise<boolean> {
    return (await this.perform("chat", focused === null ? { text } : { text, focused })) !== null;
  }

  /** Stop the assistant's current turn. */
  interruptAssistant(): void {
    void this.perform("assistant_interrupt", {});
  }

  /** The models the assistant can use; empty if they could not be looked up. Once found, they are kept. */
  async assistantModels(): Promise<AssistantModel[]> {
    this.models ??= this.perform("assistant_models", {}).then((reply) => reply?.models ?? []);
    const models = await this.models;
    if (models.length === 0) this.models = null;
    return models;
  }

  /** Choose the assistant's model and effort, from the next message on. */
  configureAssistant(model: string, effort: Effort): void {
    void this.perform("assistant_configure", { model, effort });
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

  // The editor counts positions in UTF-16 units and the kernel in characters
  // (see editor/offsets.ts): these convert on the way out and back. `cellId`
  // lets the server read the cells above when it answers from the code.

  /** Completions, from the live kernel or else the code; null if there is no connection. */
  async complete(code: string, cursor: number, cellId?: string): Promise<CompletionReply | null> {
    const fields = { code, cursor: toCharacterOffset(code, cursor), id: cellId };
    const reply = await this.connection.request("complete", fields).catch(() => null);
    if (reply === null) return null;
    return {
      ...reply,
      start: reply.start === undefined ? undefined : toUnitOffset(code, reply.start),
      end: reply.end === undefined ? undefined : toUnitOffset(code, reply.end),
    };
  }

  inspect(code: string, cursor: number, cellId?: string): Promise<InspectReply | null> {
    const fields = { code, cursor: toCharacterOffset(code, cursor), id: cellId };
    return this.connection.request("inspect", fields).catch(() => null);
  }

  /** Where the name under the cursor is defined; `{}` if that is not in a file, null if the server cannot say now. */
  locate(code: string, cursor: number, cellId?: string): Promise<LocateReply | null> {
    const fields = { code, cursor: toCharacterOffset(code, cursor), id: cellId };
    return this.connection.request("locate", fields).catch(() => null);
  }

  /** The signatures of the call the cursor is in; null if there is no connection. */
  signature(code: string, cursor: number, cellId?: string): Promise<SignatureReply | null> {
    const fields = { code, cursor: toCharacterOffset(code, cursor), id: cellId };
    return this.connection.request("signature", fields).catch(() => null);
  }

  // ---- the terminal ----

  /** Run code in the terminal (`execute`), or put it there to be edited first; false if refused (the participant is told why). */
  async runInTerminal(code: string, execute: boolean): Promise<boolean> {
    const reply = await this.perform("terminal_run", { code, execute });
    if (reply?.busy) {
      // The lines would have gone to that program, not to the shell.
      const message =
        `The terminal is busy with ${reply.busy}, so nothing was put there. ` +
        "Stop it in the terminal (Ctrl+C) or let it finish, then try again.";
      this.dispatch({ type: "notice", notice: { kind: "error", message } });
    }
    return reply !== null;
  }

  /** End the terminal's session: what runs there stops, and the next terminal opened is a new one. */
  async endTerminal(): Promise<void> {
    await this.perform("terminal_end", {});
  }

  // ---- forwarded ports ----

  /** Forward a port of the machine to the browser; false if refused (the participant is told why). */
  async addPort(port: number): Promise<boolean> {
    return (await this.perform("add_port", { port })) !== null;
  }

  /** Stop forwarding a port. */
  async removePort(port: number): Promise<void> {
    await this.perform("remove_port", { port });
  }

  /** Stop the server the assistant started that listens on a port. */
  async stopServer(port: number): Promise<void> {
    await this.perform("stop_server", { port });
  }

  /** Tell the server a hint was opened, for the instructors' record of what people need. */
  noteHintOpened(cell: string, summary: string): void {
    void this.connection.request("hint_opened", { cell, summary }).catch(() => null);
  }

  // ---- people ----

  /** The name the others see for this browser, remembered here for next time; "" for none. */
  setName(name: string): void {
    const trimmed = name.trim();
    if (trimmed) localStorage.setItem(NAME_KEY, trimmed);
    else localStorage.removeItem(NAME_KEY);
    void this.connection.request("set_name", { name: trimmed }).catch(() => null);
  }

  /** The name this browser gave before; "" if it gave none. */
  savedName(): string {
    return localStorage.getItem(NAME_KEY) ?? "";
  }

  /** Tell the others which cell this tab is working in. */
  setFocus(cell: string | null): void {
    void this.connection.request("set_focus", { cell }).catch(() => null);
  }

  // ---- labs ----

  /** The labs that can be opened, or null if the server could not say. */
  async listLabs(): Promise<LabEntry[] | null> {
    const reply = await this.connection.request("list_labs", {}).catch(() => null);
    return reply?.labs ?? null;
  }

  /** Copy this lab to work on alone; null if the server refused (the participant is told why). */
  copyLab(owner: string): Promise<CopiedLab | null> {
    return this.perform("copy_lab", { owner });
  }

  /** Close this lab and open another; resolves to false if the server refused (the participant is told why). */
  async openLab(path: string): Promise<boolean> {
    return (await this.perform("open_lab", { path })) !== null;
  }

  // ---- an update of the handed-out lab ----

  /** Have the assistant merge it into this copy. */
  async mergeLabUpdate(): Promise<void> {
    await this.perform("merge_lab_update", {});
  }

  /** What it changed; null if the server refused (the participant is told why). */
  labUpdateChanges(): Promise<LabUpdateChanges | null> {
    return this.perform("lab_update_changes", {});
  }

  /** Hide it until the next one. */
  async dismissLabUpdate(): Promise<void> {
    await this.perform("dismiss_lab_update", {});
  }

  /** The participant merged it by hand. */
  async finishLabUpdate(): Promise<void> {
    await this.perform("finish_lab_update", {});
  }

  /** The lab's files on GitHub; null if the server could not say. */
  fileLinks(): Promise<FileLinks | null> {
    return this.connection.request("file_links", {}).catch(() => null);
  }

  /**
   * Rejects with the server's explanation if the file cannot be shown. With `ifChanged`, the stamp
   * of the copy the page has, an unchanged file is answered with `unchanged` instead of its text.
   */
  readFile(path: string, ifChanged?: string): Promise<FileContent | FileUnchanged> {
    return this.connection.request("read_file", ifChanged === undefined ? { path } : { path, if_changed: ifChanged });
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
    // The widgets of a lab die with its kernel; another lab brings another kernel.
    if ((event.type === "init" || event.type === "no_lab") && this.state.loaded) {
      if (event.type === "no_lab" || isAnotherLab(this.state, event.path)) this.comms.reset();
    }
    this.dispatch({ type: "server", event, at: Date.now() });
    // Each connection is a new tab to the server: tell it again who this is.
    if ((event.type === "init" || event.type === "no_lab") && this.savedName()) {
      void this.connection.request("set_name", { name: this.savedName() }).catch(() => null);
    }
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
    // Edits go first, so a run runs what is on screen.
    await this.flushEdits();
    try {
      return await this.connection.request(op, fields);
    } catch (error) {
      // Meant for the lab this tab showed before another was opened: the page now shows the new one.
      if (!(error instanceof OperationError && error.code === "lab_changed")) this.report(error);
      return null;
    }
  }

  private report(error: unknown): void {
    const message = error instanceof Error ? error.message : String(error);
    this.dispatch({ type: "notice", notice: { kind: "error", message } });
  }

  /** After a reconnect: edits that never got through are sent again (the store kept only those still valid). */
  private resendUnconfirmedEdits(): void {
    this.connectionNumber += 1;
    const unconfirmed: EditTarget[] = [];
    for (const cell of this.state.cells) {
      if (cell.unconfirmedSource) unconfirmed.push({ id: cell.id, field: null });
      for (const field of Object.keys(cell.unconfirmedFields)) unconfirmed.push({ id: cell.id, field });
    }
    this.edits.reconnected(unconfirmed);
  }
}
