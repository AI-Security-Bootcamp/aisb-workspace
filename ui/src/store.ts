// What this tab knows about the lab, and how each event changes it.
//
// The server owns the notebook. This state mirrors it, plus the little that is
// local to the tab: edits typed here that the server has not confirmed yet, when
// a run started by this browser's clock, and the notice shown at the bottom of the page.
// `reduce` is a pure function, so every rule in here can be unit-tested.

import type { ConnectionStatus } from "./connection";
import { rebase } from "./merge";
import type {
  AssistantSnapshot,
  Cell,
  CellSourceEvent,
  ChatItem,
  Diagnostics,
  FieldValue,
  Forward,
  InputRequestEvent,
  InstanceLabel,
  KernelState,
  LabReloadedEvent,
  LabUpdate,
  ListedFile,
  Person,
  NotebookSnapshot,
  Output,
  OutputChange,
  ServerEvent,
  UndoneEvent,
  View,
} from "./protocol";

/** One output of a cell. `key` stays the same while the output is appended to or replaced. */
export interface OutputItem {
  key: number;
  output: Output;
}

export interface CellState extends Omit<Cell, "outputs"> {
  outputs: OutputItem[];
  /** When the current run started, by this browser's clock (ms since the epoch); null when the cell is not running. */
  runStartedAt: number | null;
  /** The source the server has. `source` is ahead of it while `unconfirmedSource` is set. */
  serverSource: string;
  /**
   * The source this tab last sent and has had no answer to; null once answered.
   * If the connection drops before the answer, the server may or may not have it.
   */
  sentSource: string | null;
  /**
   * Typing in this tab that the server has not confirmed yet. Until it has,
   * the local text wins over what the server sends for this cell, so an echo of
   * an earlier keystroke cannot overwrite what was typed after it.
   */
  unconfirmedSource: boolean;
  /** The same for form fields, by field name: values set here and not confirmed yet. */
  unconfirmedFields: Record<string, FieldValue>;
}

/** An `input()` call that is waiting for the participant. */
export interface InputRequest {
  cellId: string;
  prompt: string;
  password: boolean;
}

/** A short message at the bottom of the page. */
export type Notice =
  | { kind: "cell_deleted" }
  | { kind: "error"; message: string }
  /** Stays until dismissed; `undoable` only while the reload is still the latest change. */
  | ({ kind: "lab_reloaded"; undoable: boolean } & Omit<LabReloadedEvent, "type">)
  /** Offers the opposite (redo after an undo) only while it is still the latest change. */
  | ({ kind: "undone"; undoable: boolean } & Omit<UndoneEvent, "type">)
  /**
   * Someone else's change (a partner, the assistant, the lab file) replaced text this tab had
   * typed but not yet got to the server: in each of `lost`, `mine` is that text. `by` says
   * whose change it was (null when not known, or when several made them).
   */
  | { kind: "typing_replaced"; lost: LostTyping[]; by: ChangeBy }
  /**
   * Another lab was opened (by a partner, say) while this tab's typing in `lab` was on its
   * way: it never reached that lab's file. `texts` holds it, for the participant to copy.
   */
  | { kind: "typing_left_behind"; lab: string; texts: string[] }
  /** A server started in the terminal is listening, and Workspace forwards its port. */
  | { kind: "port_forwarded"; port: number; label: string };

/** Text typed in a cell that another change replaced before it reached the server. */
export interface LostTyping {
  cellId: string;
  mine: string;
}

/** Whose change replaced typing: a tab (a partner), the assistant, or something else (the lab file, an undo). */
export type ChangeBy = { tab: string } | { assistant: true } | null;

/** Each cell's id and source, in order: enough to tell whether the lab file is up to date. */
type SavedContent = readonly (readonly [id: string, source: string])[];

export interface WorkspaceState {
  connection: ConnectionStatus;
  /** False until the server first says what is open. */
  loaded: boolean;
  /** False while no lab is open: the page then offers the labs to open. */
  labOpen: boolean;
  /** The server's name for this tab; edits it makes come back with this `origin`. */
  tab: string;
  title: string;
  path: string;
  cells: CellState[];
  files: ListedFile[];
  /** The pages the assistant made for this lab. */
  views: View[];
  kernel: KernelState;
  diagnostics: Diagnostics;
  authoring: boolean;
  canUndo: boolean;
  canRedo: boolean;
  input: InputRequest | null;
  /** How far this browser's clock is ahead of the server's, in ms; 0 until it has been measured. */
  clockSkew: number;
  /** The conversation with the assistant; null when Workspace runs without one. */
  assistant: AssistantSnapshot | null;
  notice: Notice | null;
  /** What the lab file held when the server last wrote it. */
  savedContent: SavedContent;
  /** Why the lab is not being saved, in the server's words; "" while saving works. */
  saveProblem: string;
  /** The Python environment the lab's code runs in, as the server names it; "" if none. */
  environment: string;
  /** An update of the handed-out lab that this copy of it does not have yet; null if there is none to show. */
  labUpdate: LabUpdate | null;
  /** Everyone connected to this Workspace, this tab included. */
  people: Person[];
  /** The ports Workspace forwards to the browser; null until the server has said. */
  ports: Forward[] | null;
  /** Which Workspace this is; null until the server says. */
  instance: InstanceLabel | null;
  /** False once the browser was found not to open `<port>.localhost` addresses (ports/check.ts). */
  relayedAddressesWork: boolean;
  nextOutputKey: number;
}

export type Action =
  /** `at` is when the event arrived (ms since the epoch). */
  | { type: "server"; event: ServerEvent; at: number }
  | { type: "connection"; status: ConnectionStatus }
  | { type: "local_source"; id: string; source: string }
  | { type: "local_field"; id: string; name: string; value: FieldValue }
  /** This tab sent `source` as the cell's source; the server's answer is still to come. */
  | { type: "source_sent"; id: string; source: string }
  /** The server has dealt with every edit this tab sent for a cell's source (`field: null`) or form field. */
  | { type: "confirmed"; id: string; field: string | null }
  | { type: "input_answered" }
  /** The browser's clock was compared with the server's; `at` is when (ms since the epoch). */
  | { type: "clock"; skew: number; at: number }
  | { type: "notice"; notice: Notice | null }
  | { type: "relayed_addresses_fail" };

export const initialState: WorkspaceState = {
  connection: "connecting",
  loaded: false,
  labOpen: false,
  tab: "",
  title: "",
  path: "",
  cells: [],
  files: [],
  views: [],
  kernel: { status: "starting", message: "" },
  diagnostics: {},
  authoring: false,
  canUndo: false,
  canRedo: false,
  input: null,
  clockSkew: 0,
  assistant: null,
  notice: null,
  savedContent: [],
  saveProblem: "",
  environment: "",
  labUpdate: null,
  people: [],
  ports: null,
  instance: null,
  relayedAddressesWork: true,
  nextOutputKey: 1,
};

export function reduce(state: WorkspaceState, action: Action): WorkspaceState {
  switch (action.type) {
    case "server":
      return applyEvent(state, action.event, action.at);
    case "connection":
      return { ...state, connection: action.status };
    case "relayed_addresses_fail":
      return { ...state, relayedAddressesWork: false };
    case "local_source":
      return {
        ...updateCell(state, action.id, () => ({ source: action.source, unconfirmedSource: true })),
        notice: withoutUndoOffer(state.notice),
      };
    case "local_field":
      return {
        ...updateCell(state, action.id, (cell) => ({
          unconfirmedFields: { ...cell.unconfirmedFields, [action.name]: action.value },
        })),
        notice: withoutUndoOffer(state.notice),
      };
    case "source_sent":
      return updateCell(state, action.id, () => ({ sentSource: action.source }));
    case "confirmed":
      return updateCell(state, action.id, (cell) => {
        // Everything sent was answered and nothing newer waits: the server's text is the cell's now.
        // It differs from what is shown only where the server merged someone else's edit in.
        if (action.field === null) return { unconfirmedSource: false, sentSource: null, source: cell.serverSource };
        const unconfirmedFields = { ...cell.unconfirmedFields };
        delete unconfirmedFields[action.field];
        return { unconfirmedFields };
      });
    case "input_answered":
      return { ...state, input: null };
    case "clock":
      return {
        ...state,
        clockSkew: action.skew,
        cells: state.cells.map((cell) =>
          cell.status === "running" && cell.run_started_at !== null
            ? { ...cell, runStartedAt: browserTime(cell.run_started_at, action.skew, action.at) }
            : cell,
        ),
      };
    case "notice":
      // Typing that was lost must not be missed: other notices wait until it is dismissed.
      if (action.notice !== null && isLostTyping(state.notice)) return state;
      return { ...state, notice: action.notice };
  }
}

// ---- selectors ----

/** Whether anything is running or waiting to run. */
export function isRunning(state: WorkspaceState): boolean {
  return state.kernel.status === "busy" || state.cells.some((cell) => cell.status !== "idle");
}

/** Whether the assistant changed or added this cell and the participant has not kept or reverted that yet. */
export function awaitsReview(cell: Pick<Cell, "review_baseline" | "review_added">): boolean {
  return cell.review_baseline !== null || cell.review_added;
}

/** Whether this tab holds edits (code or form fields) that the server has not confirmed yet. */
export function hasUnsentEdits(state: WorkspaceState): boolean {
  return state.cells.some(
    (cell) =>
      (cell.unconfirmedSource && cell.source !== cell.serverSource) || Object.keys(cell.unconfirmedFields).length > 0,
  );
}

/** Whether the lab differs from what the server last wrote to the lab file. */
export function hasUnsavedChanges(state: WorkspaceState): boolean {
  const saved = state.savedContent;
  return (
    hasUnsentEdits(state) ||
    state.cells.length !== saved.length ||
    state.cells.some((cell, index) => cell.id !== saved[index][0] || cell.source !== saved[index][1])
  );
}

/**
 * A moment the server timed (seconds, by its clock) as this browser's clock
 * would have shown it. The two clocks may disagree: `clockSkew` corrects for
 * what was measured, and whatever error is left can never put the moment after
 * `now`, so a time counted from it is never negative.
 */
export function browserTime(serverSeconds: number, clockSkew: number, now: number): number {
  return Math.min(now, serverSeconds * 1000 + clockSkew);
}

/** The value a form field shows: what was set in this tab if that is still unconfirmed, else the server's. */
export function fieldValue(cell: CellState, name: string, serverValue: FieldValue): FieldValue {
  return name in cell.unconfirmedFields ? cell.unconfirmedFields[name] : serverValue;
}

// ---- server events ----

function applyEvent(state: WorkspaceState, event: ServerEvent, at: number): WorkspaceState {
  switch (event.type) {
    case "init": {
      const another = isAnotherLab(state, event.path);
      const leftBehind = another ? typingLeftBehind(state) : null;
      const adopted = adoptSnapshot(another ? freshState(state) : state, event, at);
      return {
        ...adopted,
        notice: leftBehind ?? adopted.notice,
        tab: event.tab,
        loaded: true,
        labOpen: true,
        assistant: event.assistant,
        instance: event.instance,
        // Nothing says whether the file is up to date when a tab connects: assume it
        // holds what the server has. If a save is still due, a `saved` event follows.
        savedContent: event.cells.map((cell) => [cell.id, cell.source] as const),
      };
    }
    case "lab_reloaded":
      if (isLostTyping(state.notice)) return state; // the cells' bars still show the reload
      return {
        ...state,
        notice: {
          kind: "lab_reloaded",
          undoable: true,
          changed: event.changed,
          added: event.added,
          removed: event.removed,
          conflicts: event.conflicts,
        },
      };
    case "views":
      return { ...state, views: event.views };
    case "lab_update":
      return { ...state, labUpdate: event.lab_update };
    case "no_lab":
      return {
        ...freshState(state),
        tab: event.tab,
        loaded: true,
        instance: event.instance,
        notice: typingLeftBehind(state),
      };
    case "notebook":
      return adoptSnapshot(state, event, at);
    case "cell_source": {
      const fromThisTab = event.origin === state.tab;
      const before = state.cells.find((cell) => cell.id === event.id);
      const by: ChangeBy =
        event.actor === "assistant" ? { assistant: true } : event.origin ? { tab: event.origin } : null;
      // Someone else's edit, while this tab has typing on its way: carry the typing over onto it.
      const merged =
        !fromThisTab && before?.unconfirmedSource ? rebase(before.serverSource, before.source, event.source) : null;
      if (merged !== null) {
        return {
          ...updateCell(state, event.id, (cell) => ({
            ...withServerSource(cell, event, false),
            source: merged,
            unconfirmedSource: merged !== event.source, // still to be sent, on top of their edit
          })),
          canUndo: event.can_undo,
          canRedo: event.can_redo,
          notice: withoutUndoOffer(state.notice),
        };
      }
      return {
        ...updateCell(state, event.id, (cell) => withServerSource(cell, event, fromThisTab)),
        canUndo: event.can_undo,
        canRedo: event.can_redo,
        notice: fromThisTab
          ? withoutUndoOffer(state.notice)
          : withLostTyping(state.notice, replacedTyping(before, event.source), by),
      };
    }
    case "presence":
      return { ...state, people: event.people };
    case "ports":
      return { ...state, ports: event.forwards, notice: state.notice ?? newlyForwarded(state.ports, event.forwards) };
    case "undone":
      if (isLostTyping(state.notice)) return state;
      return {
        ...state,
        notice: {
          kind: "undone",
          undoable: true,
          direction: event.direction,
          by: event.by,
          changed: event.changed,
          added: event.added,
          removed: event.removed,
        },
      };
    case "cell_run": {
      const next = updateCell(state, event.id, (cell) => ({
        status: event.status,
        execution_count: event.execution_count,
        executed_source: event.executed_source,
        run_ok: event.run_ok,
        run_by: event.run_by,
        run_started_at: event.run_started_at,
        has_run: event.has_run,
        worked_source: event.worked_source,
        // A run seen to start began just now, whatever the two clocks say.
        runStartedAt: event.status !== "running" ? null : cell.status === "running" ? cell.runStartedAt : at,
        // Outputs kept from an earlier session are replaced as soon as the cell runs in this one.
        outputs_are_old: event.status === "running" ? false : cell.outputs_are_old,
      }));
      // A cell that is no longer running cannot be waiting for input.
      const inputOver = state.input?.cellId === event.id && event.status !== "running";
      return inputOver ? { ...next, input: null } : next;
    }
    case "cell_output": {
      let nextOutputKey = state.nextOutputKey;
      const next = updateCell(state, event.id, (cell) => {
        const applied = applyOutputChanges(cell.outputs, event.changes, nextOutputKey);
        nextOutputKey = applied.nextKey;
        return { outputs: applied.outputs };
      });
      return { ...next, nextOutputKey };
    }
    case "input_request":
      return { ...state, input: inputRequest(event) };
    case "input_answered":
      // Whichever tab answered, the question is no longer open.
      return state.input?.cellId === event.id ? { ...state, input: null } : state;
    case "kernel":
      return { ...state, kernel: { status: event.status, message: event.message } };
    case "diagnostics":
      return { ...state, diagnostics: event.diagnostics };
    case "saved":
      return {
        ...state,
        savedContent: state.cells.map((cell) => [cell.id, cell.serverSource] as const),
        saveProblem: "",
      };
    case "save_failed":
      return { ...state, saveProblem: event.message };
    case "chat_item":
      return withChat(state, (chat) => withChatItem(chat, event.item));
    case "chat_delta":
      return withChat(state, (chat) =>
        chat.map((item) =>
          item.id === event.id && item.kind === "assistant" ? { ...item, text: item.text + event.text } : item,
        ),
      );
    case "chat_reset":
      return withChat(state, () => []);
    case "assistant_state": {
      if (state.assistant === null) return state;
      const { running, background_tasks, model, effort } = event;
      return { ...state, assistant: { ...state.assistant, running, background_tasks, model, effort } };
    }
    case "comm":
      // Widgets take these straight from the connection (see workspace.ts); they are no part of this state.
      return state;
    default:
      // An event this build does not know (a newer server sent it): the state stays as it is.
      return state;
  }
}

/** Change the conversation; a tab without an assistant has none to change. */
function withChat(state: WorkspaceState, change: (chat: ChatItem[]) => ChatItem[]): WorkspaceState {
  if (state.assistant === null) return state;
  return { ...state, assistant: { ...state.assistant, chat: change(state.assistant.chat) } };
}

/** Put a chat item in place of the one with its id, or at the end if it is new. */
function withChatItem(chat: ChatItem[], item: ChatItem): ChatItem[] {
  const index = chat.findIndex((known) => known.id === item.id);
  return index < 0 ? [...chat, item] : chat.with(index, item);
}

/** Apply `cell_output` changes in order. Unchanged outputs keep their identity, so they are not redrawn. */
export function applyOutputChanges(
  outputs: OutputItem[],
  changes: OutputChange[],
  nextKey: number,
): { outputs: OutputItem[]; nextKey: number } {
  let result = outputs;
  for (const change of changes) {
    if (change.kind === "clear") {
      result = [];
    } else if (change.kind === "append") {
      result = [...result, { key: nextKey++, output: change.output }];
    } else {
      const current = result[change.index];
      if (current === undefined) continue; // not an output we know of: the next snapshot will put it right
      let output: Output;
      if (change.kind === "replace") output = change.output;
      else if (current.output.output_type === "stream")
        output = { ...current.output, text: current.output.text + change.text };
      else continue;
      result = result.with(change.index, { key: current.key, output });
    }
  }
  return { outputs: result, nextKey };
}

function withServerSource(cell: CellState, event: CellSourceEvent, fromThisTab: boolean): Partial<CellState> {
  // An echo of this tab's own typing may be older than what the editor shows by now.
  const keepLocal = fromThisTab && cell.unconfirmedSource;
  return {
    source: keepLocal ? cell.source : event.source,
    serverSource: event.source,
    review_baseline: event.review_baseline,
    form: event.form,
    form_broken: event.form_broken,
    unconfirmedSource: keepLocal,
    // Someone else's edit replaces whatever this tab had not got through yet.
    unconfirmedFields: fromThisTab ? cell.unconfirmedFields : {},
  };
}

function inputRequest(event: InputRequestEvent): InputRequest {
  return { cellId: event.id, prompt: event.prompt, password: event.password };
}

/** Whether `path` is a different lab from the one this tab shows (none counts as different). */
export function isAnotherLab(state: WorkspaceState, path: string): boolean {
  return !state.labOpen || state.path !== path;
}

/**
 * The state for a tab about to show another lab, or none. Nothing of the old lab may carry
 * over: its cell ids mean other cells in the new one, so unconfirmed edits would land in them.
 */
function freshState(state: WorkspaceState): WorkspaceState {
  return {
    ...initialState,
    connection: state.connection,
    clockSkew: state.clockSkew,
    people: state.people,
    ports: state.ports,
  };
}

/**
 * The notice for a server that just started listening in the terminal, if one did. Not for the
 * list a tab receives on connecting, nor for ports a participant added: they know about those. Nor
 * for a server the assistant started, which has a button in the chat.
 */
function newlyForwarded(before: Forward[] | null, after: Forward[]): Notice | null {
  if (before === null) return null;
  const listeningBefore = new Set(before.filter((forward) => forward.listening).map((forward) => forward.port));
  const started = after.find(
    (forward) => forward.listening && !forward.added && forward.server === null && !listeningBefore.has(forward.port),
  );
  return started ? { kind: "port_forwarded", port: started.port, label: started.label } : null;
}

/**
 * Text this tab typed and had not got to the server, which another change replaced (the
 * server's version wins); null if nothing typed here was lost.
 */
function replacedTyping(before: CellState | undefined, source: string): LostTyping | null {
  if (before === undefined || !before.unconfirmedSource || before.source === source) return null;
  return { cellId: before.id, mine: before.source };
}

/** `notice`, with `lost` typing added to what it already says was lost (if anything was). */
function withLostTyping(notice: Notice | null, lost: LostTyping | null, by: ChangeBy): Notice | null {
  if (lost === null) return withoutUndoOffer(notice);
  if (notice?.kind !== "typing_replaced") return { kind: "typing_replaced", lost: [lost], by };
  const others = notice.lost.filter((earlier) => earlier.cellId !== lost.cellId);
  const sameAuthor = JSON.stringify(notice.by) === JSON.stringify(by);
  return { kind: "typing_replaced", lost: [...others, lost], by: sameAuthor ? by : null };
}

/** Whether `notice` says typing was lost: it stays until dismissed, whatever else happens. */
function isLostTyping(notice: Notice | null): boolean {
  return notice?.kind === "typing_replaced" || notice?.kind === "typing_left_behind";
}

/**
 * The notice for typing (and form fields) this tab had not got to the server when another
 * lab replaced this one; the notice already shown if nothing was on its way.
 */
function typingLeftBehind(state: WorkspaceState): Notice | null {
  const texts = state.cells.flatMap((cell) => [
    ...(cell.unconfirmedSource ? [cell.source] : []),
    ...Object.entries(cell.unconfirmedFields).map(([name, value]) => `${name} = ${JSON.stringify(value)}`),
  ]);
  if (!state.labOpen || texts.length === 0) return state.notice;
  return { kind: "typing_left_behind", lab: state.title || state.path, texts };
}

/** Replace the notebook with the server's snapshot (which arrived at `at`), keeping what is local to this tab. */
function adoptSnapshot(state: WorkspaceState, snapshot: NotebookSnapshot, at: number): WorkspaceState {
  const previous = new Map(state.cells.map((cell) => [cell.id, cell]));
  let nextOutputKey = state.nextOutputKey;
  let notice = state.notice;

  const cells = snapshot.cells.map((cell): CellState => {
    const before = previous.get(cell.id);
    // Unconfirmed edits survive only if the server still has the text they were made on:
    // the text it had, or the one this tab sent last (which it may have taken just
    // before the connection dropped, with the answer lost on the way back).
    const sentIt = before?.unconfirmedSource === true && before.sentSource === cell.source;
    const keepLocal = before !== undefined && (before.serverSource === cell.source || sentIt);
    const lost = keepLocal ? null : replacedTyping(before, cell.source);
    if (lost !== null) notice = withLostTyping(notice, lost, null);
    const outputs = cell.outputs.map((output, index): OutputItem => {
      const known = before?.outputs[index];
      if (known === undefined || known.output.output_type !== output.output_type) {
        return { key: nextOutputKey++, output };
      }
      // The same output object means nothing to redraw (plots would flicker, scripts would run again).
      return sameJson(known.output, output) ? known : { key: known.key, output };
    });
    return {
      ...cell,
      source: keepLocal && before.unconfirmedSource ? before.source : cell.source,
      serverSource: cell.source,
      sentSource: keepLocal && before.unconfirmedSource ? before.sentSource : null,
      unconfirmedSource: keepLocal && before.unconfirmedSource,
      unconfirmedFields: keepLocal ? before.unconfirmedFields : {},
      outputs,
      runStartedAt: runStartOf(cell, before, state.clockSkew, at),
    };
  });

  return {
    ...state,
    title: snapshot.title,
    path: snapshot.path,
    cells,
    files: snapshot.files,
    views: snapshot.views,
    kernel: snapshot.kernel,
    diagnostics: snapshot.diagnostics,
    authoring: snapshot.authoring,
    canUndo: snapshot.can_undo,
    canRedo: snapshot.can_redo,
    input: snapshot.input_request && inputRequest(snapshot.input_request),
    saveProblem: snapshot.save_problem ?? "",
    environment: snapshot.environment ?? "",
    labUpdate: snapshot.lab_update ?? null,
    notice: withoutUndoOffer(notice),
    nextOutputKey,
  };
}

/** When a cell in a snapshot started its current run, by this browser's clock; null if it is not running. */
function runStartOf(cell: Cell, before: CellState | undefined, clockSkew: number, at: number): number | null {
  if (cell.status !== "running") return null;
  // A run this tab has been following keeps the start it already shows.
  if (before?.status === "running" && before.runStartedAt !== null) return before.runStartedAt;
  // One that began before this tab was looking (the page was reloaded): the server says when.
  return cell.run_started_at === null ? null : browserTime(cell.run_started_at, clockSkew, at);
}

// ---- helpers ----

function updateCell(
  state: WorkspaceState,
  id: string,
  change: (cell: CellState) => Partial<CellState>,
): WorkspaceState {
  return { ...state, cells: state.cells.map((cell) => (cell.id === id ? { ...cell, ...change(cell) } : cell)) };
}

/** "Undo" in a notice only holds while what it announces is the latest change. */
function withoutUndoOffer(notice: Notice | null): Notice | null {
  if (notice?.kind === "cell_deleted") return null;
  if ((notice?.kind === "lab_reloaded" || notice?.kind === "undone") && notice.undoable) {
    return { ...notice, undoable: false };
  }
  return notice;
}

function sameJson(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}
