// The messages between this interface and the Workspace server.
// Mirrors docs/PROTOCOL.md: change both together.

export type CellType = "code" | "markdown";
export type RunStatus = "idle" | "queued" | "running";
export type Actor = "participant" | "assistant";
export type KernelStatus = "starting" | "idle" | "busy" | "restarting" | "failed";

// ---- form cells ----

export type FieldType = "string" | "text" | "number" | "integer" | "slider" | "boolean" | "dropdown";
export type FieldValue = string | number | boolean;

export interface FormField {
  /** The Python variable the field sets. */
  name: string;
  /** What to call the field instead of the variable's name; "" if the author gave none. */
  label: string;
  /** A line of explanation shown under the field; "" if there is none. */
  help: string;
  type: FieldType;
  value: FieldValue;
  /** Choices of a dropdown. */
  options: string[];
  /** A dropdown that also accepts typed text. */
  allow_input: boolean;
  /** Bounds of a slider. */
  min: number | null;
  max: number | null;
  step: number | null;
}

export interface Form {
  title: string;
  description: string;
  fields: FormField[];
}

// ---- outputs (Jupyter's nbformat) ----

export interface StreamOutput {
  output_type: "stream";
  name: "stdout" | "stderr";
  text: string;
}

export interface DisplayOutput {
  output_type: "display_data" | "execute_result";
  data: Record<string, unknown>;
  metadata: Record<string, unknown>;
  execution_count?: number | null;
  /** Server-side bookkeeping for `update_display`; not part of what is drawn. */
  display_id?: string;
}

export interface ErrorOutput {
  output_type: "error";
  ename: string;
  evalue: string;
  traceback: string[];
}

export type Output = StreamOutput | DisplayOutput | ErrorOutput;

export type OutputChange =
  | { kind: "clear" }
  | { kind: "append"; output: Output }
  | { kind: "append_text"; index: number; text: string }
  | { kind: "replace"; index: number; output: Output };

// ---- the notebook ----

export interface CellOptions {
  exercise?: string;
  /** `false`: no reference solution; a string: the file that holds it (the answer is text, not code). */
  solution?: boolean | string;
  hide_code?: boolean;
  editable?: boolean;
  /** With `editable`: what to write here, shown greyed out while the cell is empty. */
  placeholder?: string;
  prompts?: string[];
  [option: string]: unknown;
}

/** The assistant, or another program through the lab file (an editor, an agent, git). */
export type ReviewBy = "assistant" | "outside" | "outside_conflict";

export interface Cell {
  id: string;
  cell_type: CellType;
  source: string;
  title: string;
  options: CellOptions;
  /** Instruction cell: cannot be edited, moved or deleted. */
  locked: boolean;
  /** The source before changes that await review ("" if the cell was empty); null when nothing awaits review. */
  review_baseline: string | null;
  /** Who made the change under review; `outside_conflict`: the lab file changed a cell that was also edited here. */
  review_by: ReviewBy | null;
  /** The cell itself is new and awaits review: reverting removes it. */
  review_added: boolean;
  form: Form | null;
  /** The cell has form fields but its code does not parse just now, which is why `form` is null. */
  form_broken: boolean;
  has_solution: boolean;
  /** The cell can be reset to how it was handed out (`reset_cell`). */
  has_original: boolean;
  status: RunStatus;
  outputs: Output[];
  /** The outputs were restored from an earlier run of Workspace; the cell has not run in the current kernel. */
  outputs_are_old: boolean;
  execution_count: number | null;
  /** The source that last ran in this kernel; null if the cell has not run. */
  executed_source: string | null;
  /** Whether that run finished without error; null while running or if not run. */
  run_ok: boolean | null;
  run_by: Actor | null;
  /** When the last run started, in seconds since the epoch by the server's clock; null if the cell has not run. */
  run_started_at: number | null;
  /** The cell was ever run, also in an earlier kernel. */
  has_run: boolean;
  /** The source that last ran without an error, also in an earlier kernel; null if there is none. */
  worked_source: string | null;
}

export interface Diagnostic {
  /** Zero-based positions within the cell's source. */
  line: number;
  column: number;
  end_line: number;
  end_column: number;
  message: string;
  code: string;
  severity: "error" | "warning";
}

export type Diagnostics = Record<string, Diagnostic[]>;

export interface ListedFile {
  /** As written in the lab's header: pass it to `read_file`. */
  path: string;
  /** As the participant should see it. */
  name: string;
}

export interface KernelState {
  status: KernelStatus;
  message: string;
}

export interface NotebookSnapshot {
  title: string;
  path: string;
  cells: Cell[];
  files: ListedFile[];
  views: View[];
  kernel: KernelState;
  diagnostics: Diagnostics;
  authoring: boolean;
  can_undo: boolean;
  can_redo: boolean;
  /** The `input()` call that is still waiting for an answer, if any. */
  input_request: InputRequestEvent | null;
  /** Why the lab is not being saved, in words for the participant; "" while saving works. */
  save_problem: string;
  /** The virtual environment the lab's code runs in (relative to the repository when inside it); "" if none. */
  environment?: string;
  /** The handed-out lab was updated since this copy was made; null if not, or if that was put off. */
  lab_update?: LabUpdate | null;
}

/** A page the assistant made for the lab, which opens at an address of its own (views/address.ts). */
export interface View {
  name: string;
  title: string;
  /** Grows when the assistant shows it again: an open page is then out of date. */
  revision: number;
  /** Files that Workspace serves, or a server the assistant started. */
  kind: "files" | "server";
  /** Its server forbids showing it in a frame: it opens in a new tab only. */
  unframed: boolean;
}

/** A version of the handed-out lab that the open copy of it does not have yet. */
export interface LabUpdate {
  version: string;
  /** Its tests or helper files changed since Python loaded them. */
  restart: boolean;
}

/** The handed-out lab when the copy was made (null if git does not have that version) and now. */
export interface LabUpdateChanges {
  before: string | null;
  after: string;
}

// ---- the assistant's chat ----

export type ToolStatus = "running" | "ok" | "error" | "cancelled";

/** The participant's message. `cell` is the cell they were looking at, if any. */
export interface UserChatItem {
  id: string;
  kind: "user";
  text: string;
  cell: string | null;
}

/** The assistant's reply, in Markdown. `streaming` while it is still being written. */
export interface AssistantChatItem {
  id: string;
  kind: "assistant";
  text: string;
  streaming: boolean;
}

/**
 * One tool call. Notebook tools go by their short names (`run_cells`,
 * `edit_cell`, …); Claude Code's own tools keep theirs (`Read`, `Bash`, …).
 */
export interface ToolChatItem {
  id: string;
  kind: "tool";
  name: string;
  /** Empty until the model has finished writing the call. */
  input: Record<string, unknown>;
  status: ToolStatus;
  /** What the tool returned, as text, once it has finished. */
  result?: string;
}

export interface ErrorChatItem {
  id: string;
  kind: "error";
  text: string;
}

/** Closes a turn: how long it took and what it cost. */
export interface TurnEndChatItem {
  id: string;
  kind: "turn_end";
  duration_ms: number;
  cost_usd: number;
  interrupted: boolean;
}

/** A remark from Workspace itself, e.g. that the assistant no longer remembers what was said. */
export interface NoticeChatItem {
  id: string;
  kind: "notice";
  text: string;
}

/** A page the assistant made, for the participant to open. */
export interface ViewChatItem {
  id: string;
  kind: "view";
  name: string;
  title: string;
}

export type ChatItem =
  UserChatItem | AssistantChatItem | ToolChatItem | ErrorChatItem | TurnEndChatItem | NoticeChatItem | ViewChatItem;

export interface AssistantSnapshot {
  chat: ChatItem[];
  /** The assistant is working on a turn. */
  running: boolean;
  /** How many commands and subagents it left running in the background. */
  background_tasks: number;
  /** The id of the model that answers, or a short name such as "opus". */
  model: string;
  effort: Effort;
}

export type Effort = "low" | "medium" | "high" | "xhigh" | "max";

/** A model the participant can choose, e.g. Opus 5.5. */
export interface AssistantModel {
  id: string;
  name: string;
  family: string;
  version: string;
  /** The effort levels it has. */
  efforts: Effort[];
  /** Other names that stand for it, such as "opus". */
  aliases: string[];
}

// ---- events (server → browser) ----

/** Which Workspace this is: one checkout may run several (see README, "Running a lab"). */
export interface InstanceLabel {
  /** The checkout, as `~/aisb` when it is in the home directory. */
  checkout: string;
  /** The script of the interface this server has: a page with another one is out of date (see outdated.ts). */
  interface?: string;
  /** "" for the checkout's default Workspace, else the name it was started with (`--name`). */
  name: string;
}

export interface InitEvent extends NotebookSnapshot {
  type: "init";
  /** Identifies this tab: the `origin` of the edits it makes. */
  tab: string;
  /** Null when Workspace runs without an assistant. */
  assistant: AssistantSnapshot | null;
  instance: InstanceLabel;
}

/** Another program changed the lab file and Workspace took the change in (the `notebook` event before it has the cells). */
export interface LabReloadedEvent {
  type: "lab_reloaded";
  /** Cells whose content the file changed. */
  changed: string[];
  added: string[];
  removed: number;
  /** Of `changed`, those also edited here: the edit here is kept to restore. */
  conflicts: string[];
}

/** A browser tab connected to this Workspace, as the others see it. */
export interface Person {
  tab: string;
  /** The name its person gave, or "Guest 2". */
  name: string;
  /** An index into the interface's palette of people's colours. */
  colour: number;
  /** The cell it is working in; null if none. */
  cell: string | null;
}

/** Who is connected (this tab too): sent whenever someone joins, leaves, renames or moves to another cell. */
export interface PresenceEvent {
  type: "presence";
  people: Person[];
}

/** A port on the server's machine that Workspace relays to the browser, at `http://<port>.localhost:<Workspace's port>/`. */
export interface Forward {
  port: number;
  /** The program listening there, shortened ("inspect view --log-dir logs"); "" if unknown. */
  label: string;
  /** Added by a participant, rather than found started in the terminal. */
  added: boolean;
  /** Something listens on it now. */
  listening: boolean;
  /** Set if the assistant started it, for the view `name` of the lab at this path. */
  server: { lab: string; name: string } | null;
}

/** The forwarded ports: sent when a tab connects and whenever the list changes. */
export interface PortsEvent {
  type: "ports";
  forwards: Forward[];
}

export interface ViewsEvent {
  type: "views";
  views: View[];
}

/** The handed-out lab was updated, or the update was merged or put off (then null). */
export interface LabUpdateEvent {
  type: "lab_update";
  lab_update: LabUpdate | null;
}

/** An undo or redo, which may have undone someone else's change: what it changed, and which tab asked. */
export interface UndoneEvent {
  type: "undone";
  direction: "undo" | "redo";
  by: string | null;
  changed: string[];
  /** Cells it brought back (an undone deletion) or added. */
  added: string[];
  removed: number;
}

/** Sent instead of `init` while no lab is open: the page offers the labs to open. */
export interface NoLabEvent {
  type: "no_lab";
  tab: string;
  instance: InstanceLabel;
}

export interface NotebookEvent extends NotebookSnapshot {
  type: "notebook";
}

export interface CellSourceEvent {
  type: "cell_source";
  id: string;
  source: string;
  review_baseline: string | null;
  form: Form | null;
  form_broken: boolean;
  actor: Actor;
  /** The tab that made the edit, if a tab did. */
  origin: string | null;
  can_undo: boolean;
  can_redo: boolean;
}

export interface CellRunEvent {
  type: "cell_run";
  id: string;
  status: RunStatus;
  execution_count: number | null;
  executed_source: string | null;
  run_ok: boolean | null;
  run_by: Actor | null;
  run_started_at: number | null;
  has_run: boolean;
  worked_source: string | null;
}

export interface CellOutputEvent {
  type: "cell_output";
  id: string;
  changes: OutputChange[];
}

export interface InputRequestEvent {
  type: "input_request";
  id: string;
  prompt: string;
  password: boolean;
}

/** The waiting `input()` call of a cell was answered, by this tab or another. */
export interface InputAnsweredEvent {
  type: "input_answered";
  id: string;
}

export interface KernelEvent extends KernelState {
  type: "kernel";
}

export interface DiagnosticsEvent {
  type: "diagnostics";
  diagnostics: Diagnostics;
}

export interface SavedEvent {
  type: "saved";
}

/**
 * The lab could not be saved, or Workspace has stopped saving because another
 * program changed the file. It holds until the next `saved` event.
 */
export interface SaveFailedEvent {
  type: "save_failed";
  message: string;
}

/** A chat item was added or changed: it replaces the item with the same id. */
export interface ChatItemEvent {
  type: "chat_item";
  item: ChatItem;
}

/** More text for the assistant message being written. */
export interface ChatDeltaEvent {
  type: "chat_delta";
  id: string;
  text: string;
}

export interface AssistantStateEvent {
  type: "assistant_state";
  running: boolean;
  background_tasks: number;
  model: string;
  effort: Effort;
}

/** The conversation was cleared. */
export interface ChatResetEvent {
  type: "chat_reset";
}

/**
 * A comm message from the kernel, relayed unchanged: how widgets (ipywidgets)
 * keep their model in the kernel and their view here in step. See "Widgets" in
 * docs/PROTOCOL.md and widgets/comms.ts.
 */
export interface CommEvent {
  type: "comm";
  msg_type: "comm_open" | "comm_msg" | "comm_close";
  content: { comm_id: string; target_name?: string; data?: unknown };
  metadata: Record<string, unknown>;
  /** Binary buffers, as base64. */
  buffers: string[];
}

export interface OperationFailure {
  code: string;
  message: string;
}

export interface ReplyEvent {
  type: "reply";
  req: number;
  error?: OperationFailure;
  [field: string]: unknown;
}

/** Everything the server sends except replies, which the connection matches to their requests. */
export type ServerEvent =
  | InitEvent
  | NoLabEvent
  | LabReloadedEvent
  | LabUpdateEvent
  | ViewsEvent
  | PresenceEvent
  | PortsEvent
  | UndoneEvent
  | NotebookEvent
  | CellSourceEvent
  | CellRunEvent
  | CellOutputEvent
  | InputRequestEvent
  | InputAnsweredEvent
  | KernelEvent
  | DiagnosticsEvent
  | SavedEvent
  | SaveFailedEvent
  | ChatItemEvent
  | ChatDeltaEvent
  | AssistantStateEvent
  | ChatResetEvent
  | CommEvent;

// ---- operations (browser → server) ----

type NoFields = Record<string, never>;
type NoReply = Record<string, never>;

export interface CompletionReply {
  matches: string[];
  /** Where the matches go; absent when the kernel had nothing to say. */
  types?: (string | null)[];
  start?: number;
  end?: number;
}

export interface InspectReply {
  found: boolean;
  text?: string;
}

/** Where a name is defined. Both fields are absent when that is not in a file (the lab itself, or a built-in). */
export interface LocateReply {
  /** Absolute; `read_file` accepts it. */
  path?: string;
  /** Counted from 1. */
  line?: number;
}

export interface FileContent {
  name: string;
  text: string;
  /** Changes when the file does: sent back as `if_changed`, it spares sending an unchanged file again. */
  stamp: string;
}

/** The answer to `read_file` with `if_changed`: the file is still the copy the page has. */
export interface FileUnchanged {
  unchanged: true;
}

export interface LabEntry {
  /** What `open_lab` takes, relative to the repository Workspace started in: a handed-out lab, or a copy. */
  path: string;
  /** The file the work is in, which opens: the lab's answers file, made when the lab is first opened. */
  opens: string;
  /** Someone's personal copy of the lab listed before it. */
  copy: boolean;
  /** Null if the lab names none, or could not be read. */
  title: string | null;
}

export interface SignatureReply {
  /** The signatures of the call the cursor is in (several for an overloaded function); empty outside a call. */
  signatures: {
    /** The whole signature, e.g. `tool(x: int, flag: bool=False) -> int`. */
    label: string;
    /** Each parameter as it appears in `label`. */
    params: string[];
    /** The parameter the cursor is at; null past the last one. */
    active: number | null;
    /** The first paragraph of the function's documentation. */
    doc: string;
  }[];
}

export interface CopiedLab {
  /** Relative to the repository, as `list_labs` gives it. */
  path: string;
  /** Opens the copy in a second Workspace (run in the repository). */
  command: string;
  /** This Workspace has a fixed port (--port or the config file): a second one needs --port too. */
}

export interface FileLinks {
  /** The lab file: its path relative to the repository, and its page (null when there is none). */
  lab: { path: string; github_url: string | null };
  /** Each file the lab lists (by its path as listed) → its page, or null. */
  files: Record<string, string | null>;
  /** The branch checked out; null outside git or on a detached HEAD. */
  branch: string | null;
  /** Why there are no pages (e.g. the branch was never pushed); "" when there are. */
  reason: string;
}

/** Each operation's fields and the fields of its reply. */
export interface Operations {
  /** `base`: the source the edit was made from; the server merges the edit into changes made since. */
  set_source: { fields: { id: string; source: string; base?: string }; reply: NoReply };
  set_form_field: { fields: { id: string; name: string; value: FieldValue }; reply: NoReply };
  /** `after`: a cell id, "" for the top, absent for the end. */
  insert_cell: { fields: { source: string; cell_type: CellType; after?: string }; reply: { id: string } };
  delete_cell: { fields: { id: string }; reply: NoReply };
  move_cell: { fields: { id: string; offset: number }; reply: NoReply };
  /** Keep or revert the assistant's unreviewed edit to a cell. */
  resolve_review: { fields: { id: string; keep: boolean }; reply: NoReply };
  keep_all_reviews: { fields: NoFields; reply: NoReply };
  undo: { fields: NoFields; reply: NoReply };
  redo: { fields: NoFields; reply: NoReply };
  /** Put an exercise cell back to how it was handed out. */
  reset_cell: { fields: { id: string }; reply: NoReply };
  get_solution: { fields: { id: string }; reply: { source: string | null } };
  /** Replace the exercise's definition in the cell with the solution; refused (`solution_not_placed`) if the cell has none. */
  apply_solution: { fields: { id: string }; reply: NoReply };
  run: { fields: { ids: string[] }; reply: NoReply };
  run_above: { fields: { id: string }; reply: NoReply };
  run_all: { fields: NoFields; reply: NoReply };
  interrupt: { fields: NoFields; reply: NoReply };
  restart: { fields: NoFields; reply: NoReply };
  input_reply: { fields: { value: string }; reply: NoReply };
  /** `id`: the cell being edited, whose cells above help answer from the code while Python cannot. */
  complete: { fields: { code: string; cursor: number; id?: string }; reply: CompletionReply };
  inspect: { fields: { code: string; cursor: number; id?: string }; reply: InspectReply };
  locate: { fields: { code: string; cursor: number; id?: string }; reply: LocateReply };
  signature: { fields: { code: string; cursor: number; id?: string }; reply: SignatureReply };
  /** A comm message for the kernel; `buffers` are base64. */
  comm: {
    fields: { msg_type: CommEvent["msg_type"]; content: CommEvent["content"]; buffers: string[] };
    reply: NoReply;
  };
  /** Every open widget as the `comm_open` event that creates it in its current state: for a tab that connected late. */
  open_widgets: { fields: NoFields; reply: { widgets: CommEvent[] } };
  /** The pages on GitHub of the lab file and the files it lists, on the branch this checkout pushes to. */
  file_links: { fields: NoFields; reply: FileLinks };
  read_file: { fields: { path: string; if_changed?: string }; reply: FileContent | FileUnchanged };
  /** `focused`: the cell the participant is looking at. */
  chat: { fields: { text: string; focused?: string }; reply: NoReply };
  /** Have the assistant merge the update of the handed-out lab into this copy. */
  merge_lab_update: { fields: NoFields; reply: NoReply };
  lab_update_changes: { fields: NoFields; reply: LabUpdateChanges };
  /** Hide the update until the next one. */
  dismiss_lab_update: { fields: NoFields; reply: NoReply };
  /** The participant merged the update by hand. */
  finish_lab_update: { fields: NoFields; reply: NoReply };
  assistant_interrupt: { fields: NoFields; reply: NoReply };
  assistant_reset: { fields: NoFields; reply: NoReply };
  /** The models to choose from, by family, the newest first. */
  assistant_models: { fields: NoFields; reply: { models: AssistantModel[] } };
  assistant_configure: { fields: { model: string; effort: Effort }; reply: NoReply };
  /** The labs Workspace can open, sorted by path, each followed by the personal copies of it. */
  list_labs: { fields: NoFields; reply: { labs: LabEntry[] } };
  ping: { fields: NoFields; reply: NoFields };
  /** Close the open lab and open this one; every tab then receives its `init`. */
  open_lab: { fields: { path: string }; reply: NoReply };
  /** Copy the open lab, as on screen, to `<lab>_<owner>_answers.py` next to it, to work on alone. */
  copy_lab: { fields: { owner: string }; reply: CopiedLab };
  /** Paste code into the terminal's tmux session, and press Enter if `execute` (the default). */
  terminal_run: {
    fields: { code: string; execute: boolean };
    /** `busy`: the program in the terminal's foreground, which kept Enter from being pressed; null at a prompt. */
    reply: { ran: boolean; busy: string | null };
  };
  /** End the terminal's tmux session and what runs in it; the next one opened is new. */
  terminal_end: { fields: NoFields; reply: NoReply };
  /** Relay this port to the browser (see `Forward`). */
  add_port: { fields: { port: number }; reply: NoReply };
  /** Stop relaying it; one found in the terminal stays removed until its port closes. */
  remove_port: { fields: { port: number }; reply: NoReply };
  /** Stop the server the assistant started that listens on this port. */
  stop_server: { fields: { port: number }; reply: NoReply };
  /** A hint (`<details>` in the lab's text) was opened; recorded for the instructors. */
  hint_opened: { fields: { cell: string; summary: string }; reply: NoReply };
  /** The name the others see for this tab; "" goes back to "Guest 2". */
  set_name: { fields: { name: string }; reply: NoReply };
  /** The cell this tab is working in, shown to the others; null for none. */
  set_focus: { fields: { cell: string | null }; reply: NoReply };
}

export type OperationName = keyof Operations;
