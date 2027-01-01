import { describe, expect, it } from "vitest";
import type {
  Cell,
  CellSourceEvent,
  ChatItem,
  Form,
  FormField,
  InitEvent,
  LabReloadedEvent,
  Output,
  OutputChange,
  ServerEvent,
} from "./protocol";
import {
  type Action,
  applyOutputChanges,
  fieldValue,
  hasUnsavedChanges,
  initialState,
  isRunning,
  reduce,
  type WorkspaceState,
} from "./store";

// ---- building blocks ----

const TAB = "tab1";
const INSTANCE = { checkout: "~/aisb", name: "" };

function cell(id: string, fields: Partial<Cell> = {}): Cell {
  return {
    id,
    cell_type: "code",
    source: "",
    title: "",
    options: {},
    locked: false,
    review_baseline: null,
    review_by: null,
    review_added: false,
    form: null,
    form_broken: false,
    has_solution: false,
    has_original: false,
    status: "idle",
    outputs: [],
    outputs_are_old: false,
    execution_count: null,
    executed_source: null,
    run_ok: null,
    run_by: null,
    run_started_at: null,
    has_run: false,
    worked_source: null,
    ...fields,
  };
}

function init(cells: Cell[], fields: Partial<InitEvent> = {}): InitEvent {
  return {
    type: "init",
    tab: TAB,
    title: "Lab",
    path: "lab_workspace.py",
    cells,
    files: [],
    views: [],
    kernel: { status: "idle", message: "" },
    diagnostics: {},
    authoring: false,
    can_undo: false,
    can_redo: false,
    input_request: null,
    save_problem: "",
    assistant: null,
    instance: INSTANCE,
    ...fields,
  };
}

const LOCAL_ACTIONS = new Set([
  "connection",
  "local_source",
  "local_field",
  "source_sent",
  "confirmed",
  "input_answered",
  "clock",
  "notice",
]);

/** Apply server events (each a second after the one before) and local actions, in order. */
function after(state: WorkspaceState, ...steps: (ServerEvent | Action)[]): WorkspaceState {
  let at = 0;
  return steps.reduce<WorkspaceState>((current, step) => {
    const action = LOCAL_ACTIONS.has(step.type)
      ? (step as Action)
      : ({ type: "server", event: step as ServerEvent, at: (at += 1000) } as const);
    return reduce(current, action);
  }, state);
}

function opened(...cells: Cell[]): WorkspaceState {
  return after(initialState, init(cells));
}

function sourceEvent(id: string, source: string, fields: Partial<CellSourceEvent> = {}): CellSourceEvent {
  return {
    type: "cell_source",
    id,
    source,
    review_baseline: null,
    form: null,
    form_broken: false,
    actor: "participant",
    origin: TAB,
    can_undo: true,
    can_redo: false,
    ...fields,
  };
}

const text = (name: "stdout" | "stderr", content: string): Output => ({ output_type: "stream", name, text: content });
const html = (content: string): Output => ({
  output_type: "display_data",
  data: { "text/html": content },
  metadata: {},
});

function outputsAfter(state: WorkspaceState, id: string, changes: OutputChange[]) {
  return after(state, { type: "cell_output", id, changes }).cells.find((c) => c.id === id)!.outputs;
}

// ---- snapshots ----

describe("init", () => {
  it("fills the state from the snapshot and remembers the tab's id", () => {
    const state = after(
      initialState,
      init([cell("c01", { source: "print(1)" })], {
        title: "Day 2",
        can_undo: true,
        kernel: { status: "failed", message: "no ipykernel" },
      }),
    );

    expect(state).toMatchObject({
      loaded: true,
      tab: TAB,
      title: "Day 2",
      canUndo: true,
      kernel: { status: "failed", message: "no ipykernel" },
    });
    expect(state.cells.map((c) => [c.id, c.source])).toEqual([["c01", "print(1)"]]);
  });

  it("shows an input() call that was already waiting, with its prompt", () => {
    const waiting = { type: "input_request", id: "c01", prompt: "Name? ", password: true } as const;
    const state = after(initialState, init([cell("c01", { status: "running" })], { input_request: waiting }));

    expect(state.input).toEqual({ cellId: "c01", prompt: "Name? ", password: true });
  });
});

describe("opening another lab", () => {
  it("keeps an unsent edit when the same lab arrives again (a reconnect)", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      init([cell("c01", { source: "a" })]),
    );

    expect(state.cells[0]).toMatchObject({ source: "ab", unconfirmedSource: true });
  });

  it("drops everything from the last lab, so an unsent edit cannot land in the new lab's cell of the same id", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      init([cell("c01", { source: "other lab" })], { path: "2.2-monitoring/day2_workspace.py", title: "Monitoring" }),
    );

    expect(state.cells[0]).toMatchObject({ source: "other lab", unconfirmedSource: false });
    expect(state).toMatchObject({ labOpen: true, title: "Monitoring", path: "2.2-monitoring/day2_workspace.py" });
  });

  it("shows no lab when none is open", () => {
    const state = after(opened(cell("c01")), { type: "no_lab", tab: "tab2", instance: INSTANCE });

    expect(state).toMatchObject({ loaded: true, labOpen: false, tab: "tab2", cells: [], title: "" });
  });
});

describe("lab_reloaded", () => {
  const reloaded: LabReloadedEvent = {
    type: "lab_reloaded",
    changed: ["c01"],
    added: [],
    removed: 1,
    conflicts: [],
  };

  it("announces what the lab file changed, with Undo", () => {
    const state = after(opened(cell("c01")), reloaded);

    expect(state.notice).toEqual({
      kind: "lab_reloaded",
      undoable: true,
      changed: ["c01"],
      added: [],
      removed: 1,
      conflicts: [],
    });
  });

  it("keeps the notice after a later change, but no longer offers Undo for it", () => {
    const state = after(opened(cell("c01")), reloaded, { type: "local_source", id: "c01", source: "x" });

    expect(state.notice).toMatchObject({ kind: "lab_reloaded", undoable: false });
  });
});

describe("pairing", () => {
  it("knows who is connected", () => {
    const people = [{ tab: "tab2", name: "Sam", colour: 1, cell: "c01" }];

    expect(after(opened(cell("c01")), { type: "presence", people }).people).toEqual(people);
  });

  describe("forwarded ports", () => {
    const inspect = { port: 7575, label: "inspect view", added: false, listening: true, server: null };

    it("keeps the list, and keeps it when another lab is opened", () => {
      const state = after(opened(cell("c01")), { type: "ports", forwards: [inspect] });

      expect(state.ports).toEqual([inspect]);
      expect(after(state, init([cell("c09")], { path: "other_workspace.py" })).ports).toEqual([inspect]);
    });

    it("says when a server started in the terminal begins to listen", () => {
      const state = after(opened(cell("c01")), { type: "ports", forwards: [] }, { type: "ports", forwards: [inspect] });

      expect(state.notice).toEqual({ kind: "port_forwarded", port: 7575, label: "inspect view" });
    });

    it("stays quiet about the list a tab receives on connecting, and about ports someone added", () => {
      expect(after(opened(cell("c01")), { type: "ports", forwards: [inspect] }).notice).toBeNull();
      const added = { port: 3000, label: "", added: true, listening: true, server: null };
      const assistants = { ...inspect, port: 8123, server: { lab: "lab_answers.py", name: "live" } };
      expect(
        after(opened(cell("c01")), { type: "ports", forwards: [] }, { type: "ports", forwards: [added, assistants] })
          .notice,
      ).toBeNull();
    });

    it("does not cover another notice", () => {
      const state = after(
        opened(cell("c01")),
        { type: "ports", forwards: [] },
        { type: "notice", notice: { kind: "error", message: "No." } },
        { type: "ports", forwards: [inspect] },
      );

      expect(state.notice).toEqual({ kind: "error", message: "No." });
    });
  });

  it("says what an undo changed and who asked, offering Redo", () => {
    const state = after(opened(cell("c01")), {
      type: "undone",
      direction: "undo",
      by: "tab2",
      changed: ["c01"],
      added: [],
      removed: 0,
    });

    expect(state.notice).toMatchObject({ kind: "undone", undoable: true, by: "tab2", changed: ["c01"] });
  });

  it("says so when a partner's edit replaced what this tab had typed but not sent", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "a + mine" },
      sourceEvent("c01", "a + theirs", { origin: "tab2" }),
    );

    expect(state.cells[0].source).toBe("a + theirs");
    expect(state.notice).toEqual({
      kind: "typing_replaced",
      lost: [{ cellId: "c01", mine: "a + mine" }],
      by: { tab: "tab2" },
    });
  });

  it("says so when a reload replaced it, and keeps saying so over the reload's announcement", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "a + mine" },
      { ...init([cell("c01", { source: "from the file" })]), type: "notebook" },
      { type: "lab_reloaded", changed: ["c01"], added: [], removed: 0, conflicts: [] },
    );

    expect(state.notice).toMatchObject({ kind: "typing_replaced", lost: [{ mine: "a + mine" }], by: null });
  });

  it("lists every cell whose typing was replaced, not only the first", () => {
    const state = after(
      opened(cell("c01", { source: "a" }), cell("c02", { source: "b" })),
      { type: "local_source", id: "c01", source: "a + mine" },
      { type: "local_source", id: "c02", source: "b + mine" },
      { ...init([cell("c01", { source: "a + theirs" }), cell("c02", { source: "b + theirs" })]), type: "notebook" },
    );

    expect(state.notice).toMatchObject({
      kind: "typing_replaced",
      lost: [
        { cellId: "c01", mine: "a + mine" },
        { cellId: "c02", mine: "b + mine" },
      ],
    });
  });

  it("keeps saying typing was lost over notices that come after it", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "a + mine" },
      sourceEvent("c01", "a + theirs", { origin: "tab2" }),
      { type: "notice", notice: { kind: "error", message: "Something else went wrong." } },
    );

    expect(state.notice?.kind).toBe("typing_replaced");
  });

  it("says what was typed in a lab that a partner closed before it was sent, to copy", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "my answer" },
      { type: "local_field", id: "c01", name: "LIMIT", value: 7 },
      init([cell("c01", { source: "another lab's cell" })], { title: "Other lab", path: "other_workspace.py" }),
    );

    expect(state.cells[0].source).toBe("another lab's cell");
    expect(state.notice).toEqual({ kind: "typing_left_behind", lab: "Lab", texts: ["my answer", "LIMIT = 7"] });
  });

  it("carries this tab's unsent typing over onto a partner's edit of another line", () => {
    const base = "first = 1\nsecond = 2\n";
    const state = after(
      opened(cell("c01", { source: base })),
      { type: "local_source", id: "c01", source: "first = 1  # A\nsecond = 2\n" },
      sourceEvent("c01", "first = 1\nsecond = 2  # B\n", { origin: "tab2" }),
    );

    expect(state.cells[0]).toMatchObject({
      source: "first = 1  # A\nsecond = 2  # B\n",
      serverSource: "first = 1\nsecond = 2  # B\n",
      unconfirmedSource: true,
    });
    expect(state.notice).toBeNull();
  });

  it("shows the server's text once all of this tab's edits are answered (it may hold a partner's edit merged in)", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "a # A" },
      sourceEvent("c01", "b\na # A", { origin: TAB }),
      { type: "confirmed", id: "c01", field: null },
    );

    expect(state.cells[0]).toMatchObject({ source: "b\na # A", unconfirmedSource: false });
  });

  it("raises nothing for this tab's own echo", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      sourceEvent("c01", "a", { origin: TAB }),
    );

    expect(state.notice).toBeNull();
  });
});

describe("notebook", () => {
  it("replaces the cells with the server's list", () => {
    const state = after(opened(cell("c01"), cell("c02")), { ...init([cell("c02"), cell("c03")]), type: "notebook" });

    expect(state.cells.map((c) => c.id)).toEqual(["c02", "c03"]);
  });

  it("keeps outputs that did not change as the same objects, so they are not redrawn", () => {
    const outputs = [html("<b>plot</b>"), text("stdout", "done\n")];
    const before = opened(cell("c01", { outputs }), cell("c02"));

    const state = after(before, {
      ...init([cell("c02"), cell("c01", { outputs: structuredClone(outputs) })]),
      type: "notebook",
    });

    expect(state.cells[1].outputs[0]).toBe(before.cells[0].outputs[0]);
    expect(state.cells[1].outputs[1]).toBe(before.cells[0].outputs[1]);
  });

  it("gives outputs it has not seen new keys", () => {
    const before = opened(cell("c01", { outputs: [text("stdout", "a")] }));

    const state = after(before, {
      ...init([cell("c01", { outputs: [html("x"), text("stdout", "b")] })]),
      type: "notebook",
    });

    const keys = state.cells[0].outputs.map((item) => item.key);
    expect(new Set([...keys, before.cells[0].outputs[0].key]).size).toBe(3);
  });

  it("takes the waiting input() call from the snapshot: there, or answered meanwhile", () => {
    const request = { type: "input_request", id: "c01", prompt: "Name? ", password: true } as const;
    const running = [cell("c01", { status: "running" })];
    const asked = after(opened(...running), request);

    const stillWaiting = after(asked, { ...init(running, { input_request: request }), type: "notebook" });
    expect(stillWaiting.input).toEqual({ cellId: "c01", prompt: "Name? ", password: true });

    const answered = after(asked, { ...init(running), type: "notebook" });
    expect(answered.input).toBeNull();
  });
});

// ---- source edits and their echo ----

describe("cell_source", () => {
  it("applies an edit made elsewhere", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      sourceEvent("c01", "b", { origin: "tab2", review_baseline: "a" }),
    );

    expect(state.cells[0]).toMatchObject({ source: "b", review_baseline: "a" });
    expect(state.canUndo).toBe(true);
  });

  it("ignores the echo of this tab's own typing, which may be older than the editor", () => {
    const state = after(
      opened(cell("c01", { source: "" })),
      { type: "local_source", id: "c01", source: "pri" },
      { type: "local_source", id: "c01", source: "print" },
      sourceEvent("c01", "pri"),
    );

    expect(state.cells[0].source).toBe("print");
  });

  it("still takes the form and undo state from its own echo", () => {
    const form: Form = { title: "", description: "", fields: [] };
    const state = after(
      opened(cell("c01")),
      { type: "local_source", id: "c01", source: "x = 1  # @param" },
      sourceEvent("c01", "x = 1  # @param", { form, can_undo: true }),
    );

    expect(state.cells[0].form).toBe(form);
    expect(state.canUndo).toBe(true);
  });

  it("applies its own echo when nothing typed is waiting: a form field rewrote the code", () => {
    const state = after(opened(cell("c01", { source: "x = 1  # @param" })), sourceEvent("c01", "x = 2  # @param"));

    expect(state.cells[0].source).toBe("x = 2  # @param");
  });

  it("applies its own echo again once the server has confirmed the typing", () => {
    const state = after(
      opened(cell("c01")),
      { type: "local_source", id: "c01", source: "x = 1" },
      sourceEvent("c01", "x = 1"),
      { type: "confirmed", id: "c01", field: null },
      sourceEvent("c01", "x = 5"),
    );

    expect(state.cells[0].source).toBe("x = 5");
  });

  it("lets someone else's edit replace typing that has not got through", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      sourceEvent("c01", "rewritten", { origin: null, actor: "assistant" }),
      sourceEvent("c01", "rewritten again"),
    );

    expect(state.cells[0].source).toBe("rewritten again");
  });
});

describe("unconfirmed edits across snapshots", () => {
  it("keeps typing when the server still has the text it was typed on", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      { ...init([cell("c01", { source: "a" }), cell("c02")]), type: "notebook" },
    );

    expect(state.cells[0]).toMatchObject({ source: "ab", unconfirmedSource: true });
  });

  it("drops typing when the cell changed underneath it (an undo, or a restarted server)", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      init([cell("c01", { source: "something else" })]),
    );

    expect(state.cells[0]).toMatchObject({ source: "something else", unconfirmedSource: false });
  });
});

describe("form fields", () => {
  const threshold: FormField = {
    name: "threshold",
    label: "",
    help: "",
    type: "number",
    value: 0.5,
    options: [],
    allow_input: false,
    min: null,
    max: null,
    step: null,
  };
  const form: Form = { title: "", description: "", fields: [threshold] };

  it("shows the value set here until the server confirms it, then the server's", () => {
    const edited = after(opened(cell("c01", { form })), {
      type: "local_field",
      id: "c01",
      name: "threshold",
      value: 0.75,
    });
    expect(fieldValue(edited.cells[0], "threshold", 0.5)).toBe(0.75);

    // An echo of an earlier value must not move the field the participant is in.
    const echoed = after(edited, sourceEvent("c01", "threshold = 0.7", { form }));
    expect(fieldValue(echoed.cells[0], "threshold", 0.7)).toBe(0.75);

    const confirmed = after(echoed, { type: "confirmed", id: "c01", field: "threshold" });
    expect(fieldValue(confirmed.cells[0], "threshold", 0.7)).toBe(0.7);
  });

  it("gives way to an edit made elsewhere", () => {
    const state = after(
      opened(cell("c01", { form })),
      { type: "local_field", id: "c01", name: "threshold", value: 0.75 },
      sourceEvent("c01", "threshold = 0.1", { form, origin: null, actor: "assistant" }),
    );

    expect(fieldValue(state.cells[0], "threshold", 0.1)).toBe(0.1);
  });
});

// ---- runs ----

describe("cell_run", () => {
  const run = (fields: Partial<Extract<ServerEvent, { type: "cell_run" }>>): ServerEvent => ({
    type: "cell_run",
    id: "c01",
    status: "idle",
    execution_count: null,
    executed_source: null,
    run_ok: null,
    run_by: "participant",
    run_started_at: null,
    has_run: false,
    worked_source: null,
    ...fields,
  });

  it("follows a cell from queued through running to finished", () => {
    const queued = after(opened(cell("c01", { source: "1/0" })), run({ status: "queued" }));
    expect(queued.cells[0]).toMatchObject({ status: "queued", runStartedAt: null });
    expect(isRunning(queued)).toBe(true);

    const running = after(queued, run({ status: "running", executed_source: "1/0" }));
    expect(running.cells[0].status).toBe("running");
    expect(running.cells[0].runStartedAt).not.toBeNull();

    const finished = after(running, run({ status: "idle", executed_source: "1/0", execution_count: 3, run_ok: false }));
    expect(finished.cells[0]).toMatchObject({ status: "idle", execution_count: 3, run_ok: false, runStartedAt: null });
    expect(isRunning(finished)).toBe(false);
  });

  it("stops calling outputs old once the cell starts to run, not while it waits its turn", () => {
    const restored = opened(cell("c01", { outputs: [text("stdout", "from last week")], outputs_are_old: true }));

    const queued = after(restored, run({ status: "queued" }));
    expect(queued.cells[0].outputs_are_old).toBe(true);

    const running = after(queued, run({ status: "running" }));
    expect(running.cells[0].outputs_are_old).toBe(false);
  });

  it("keeps the start time when a running cell reports again", () => {
    const running = after(opened(cell("c01")), run({ status: "running" }));
    const again = after(running, run({ status: "running", execution_count: 1 }));

    expect(again.cells[0].runStartedAt).toBe(running.cells[0].runStartedAt);
  });

  it("times a run it sees start from the moment it saw it, whatever the server's clock says", () => {
    const anHourAhead = 3600 + 5;
    const event = run({ status: "running", run_started_at: anHourAhead });
    const running = reduce(opened(cell("c01")), { type: "server", event, at: 5000 });

    expect(running.cells[0]).toMatchObject({ runStartedAt: 5000, run_started_at: anHourAhead });
  });

  it("closes the input prompt when its cell stops running", () => {
    const state = after(
      opened(cell("c01")),
      run({ status: "running" }),
      { type: "input_request", id: "c01", prompt: "?", password: false },
      run({ status: "idle", run_ok: false }),
    );

    expect(state.input).toBeNull();
  });
});

// ---- outputs ----

describe("cell_output", () => {
  const start = opened(cell("c01", { outputs: [html("<b>one</b>"), text("stdout", "a")] }), cell("c02"));
  const [first, second] = start.cells[0].outputs;

  it("append adds an output with a key of its own and leaves the others untouched", () => {
    const outputs = outputsAfter(start, "c01", [{ kind: "append", output: text("stderr", "warning") }]);

    expect(outputs.slice(0, 2)).toEqual([first, second]);
    expect(outputs[0]).toBe(first);
    expect(outputs[2].output).toEqual(text("stderr", "warning"));
    expect([first.key, second.key]).not.toContain(outputs[2].key);
  });

  it("append_text extends one stream output in place", () => {
    const outputs = outputsAfter(start, "c01", [{ kind: "append_text", index: 1, text: "b\n" }]);

    expect(outputs[1]).toEqual({ key: second.key, output: text("stdout", "ab\n") });
    expect(outputs[0]).toBe(first);
  });

  it("replace swaps one output and keeps its key, so it is updated rather than redrawn", () => {
    const outputs = outputsAfter(start, "c01", [{ kind: "replace", index: 0, output: html("<b>two</b>") }]);

    expect(outputs[0]).toEqual({ key: first.key, output: html("<b>two</b>") });
    expect(outputs[1]).toBe(second);
  });

  it("clear removes everything", () => {
    expect(outputsAfter(start, "c01", [{ kind: "clear" }])).toEqual([]);
  });

  it("applies the changes of one event in order", () => {
    const outputs = outputsAfter(start, "c01", [
      { kind: "clear" },
      { kind: "append", output: text("stdout", "1") },
      { kind: "append_text", index: 0, text: "2" },
      { kind: "append", output: html("end") },
    ]);

    expect(outputs.map((item) => item.output)).toEqual([text("stdout", "12"), html("end")]);
  });

  it("touches only the cell the event names", () => {
    const state = after(start, { type: "cell_output", id: "c01", changes: [{ kind: "clear" }] });

    expect(state.cells[1]).toBe(start.cells[1]);
  });

  it("never reuses a key within the page", () => {
    const state = after(
      start,
      { type: "cell_output", id: "c01", changes: [{ kind: "clear" }, { kind: "append", output: text("stdout", "x") }] },
      { type: "cell_output", id: "c02", changes: [{ kind: "append", output: text("stdout", "y") }] },
    );

    const keys = [first.key, second.key, state.cells[0].outputs[0].key, state.cells[1].outputs[0].key];
    expect(new Set(keys).size).toBe(4);
  });

  it("skips a change to an output it does not have", () => {
    const changes: OutputChange[] = [
      { kind: "append_text", index: 7, text: "lost" },
      { kind: "replace", index: 7, output: html("lost") },
      { kind: "append_text", index: 0, text: "not a stream" },
    ];

    expect(applyOutputChanges(start.cells[0].outputs, changes, 100)).toEqual({
      outputs: start.cells[0].outputs,
      nextKey: 100,
    });
  });
});

// ---- the assistant ----

describe("the assistant's chat", () => {
  const question: ChatItem = { id: "m1", kind: "user", text: "Why did this fail?", cell: "c01" };
  const reply: ChatItem = { id: "m2", kind: "assistant", text: "", streaming: true };
  const withAssistant = (chat: ChatItem[] = [], running = false) =>
    after(
      initialState,
      init([cell("c01")], { assistant: { chat, running, background_tasks: 0, model: "opus", effort: "medium" } }),
    );

  it("starts from the conversation so far", () => {
    expect(withAssistant([question], true).assistant).toEqual({
      chat: [question],
      running: true,
      background_tasks: 0,
      model: "opus",
      effort: "medium",
    });
  });

  it("chat_item adds a new item at the end", () => {
    const state = after(withAssistant([question]), { type: "chat_item", item: reply });

    expect(state.assistant?.chat).toEqual([question, reply]);
  });

  it("chat_item replaces the item with the same id, where it stands", () => {
    const running: ChatItem = { id: "m2", kind: "tool", name: "run_cells", input: {}, status: "running" };
    const finished: ChatItem = { ...running, input: { cell_ids: ["c01"] }, status: "ok", result: "### c01: ok" };

    const state = after(withAssistant([question, running, reply]), { type: "chat_item", item: finished });

    expect(state.assistant?.chat).toEqual([question, finished, reply]);
  });

  it("chat_delta appends to the message being written and leaves the others as they are", () => {
    const start = withAssistant([question, reply]);

    const state = after(
      start,
      { type: "chat_delta", id: "m2", text: "The test " },
      { type: "chat_delta", id: "m2", text: "expects 0.5." },
    );

    expect(state.assistant?.chat[1]).toEqual({ ...reply, text: "The test expects 0.5." });
    expect(state.assistant?.chat[0]).toBe(start.assistant?.chat[0]);
  });

  it("chat_delta for an item that is not an assistant message changes nothing", () => {
    const state = after(withAssistant([question]), { type: "chat_delta", id: "m1", text: "stray" });

    expect(state.assistant?.chat).toEqual([question]);
  });

  it("chat_reset clears the conversation and keeps the model", () => {
    const state = after(withAssistant([question, reply], true), { type: "chat_reset" });

    expect(state.assistant).toEqual({ chat: [], running: true, background_tasks: 0, model: "opus", effort: "medium" });
  });

  it("assistant_state says whether the assistant is working, and with which model and effort", () => {
    const state = { running: true, background_tasks: 0, model: "claude-opus-5", effort: "high" } as const;
    expect(after(withAssistant([question]), { type: "assistant_state", ...state }).assistant).toEqual({
      chat: [question],
      ...state,
    });
  });

  it("survives a notebook snapshot, which does not carry it", () => {
    const state = after(withAssistant([question]), { ...init([cell("c01"), cell("c02")]), type: "notebook" });

    expect(state.assistant?.chat).toEqual([question]);
  });

  it("stays absent when Workspace runs without an assistant", () => {
    const state = after(
      opened(cell("c01")),
      { type: "chat_item", item: question },
      { type: "assistant_state", running: true, background_tasks: 0, model: "opus", effort: "medium" },
    );

    expect(state.assistant).toBeNull();
  });
});

// ---- everything else ----

describe("saved state", () => {
  it("counts a form field as unsaved until the server has it", () => {
    const changed = after(opened(cell("c01", { source: "LIMIT = 5  # @param" })), {
      type: "local_field",
      id: "c01",
      name: "LIMIT",
      value: 7,
    });

    expect(hasUnsavedChanges(changed)).toBe(true);
  });

  it("counts typing as unsaved until the server has written it", () => {
    const typed = after(opened(cell("c01", { source: "a" })), { type: "local_source", id: "c01", source: "ab" });
    expect(hasUnsavedChanges(typed)).toBe(true);

    const saved = after(typed, sourceEvent("c01", "ab"), { type: "saved" });
    expect(hasUnsavedChanges(saved)).toBe(false);
  });

  it("is still unsaved if the server wrote an older version than the editor shows", () => {
    const state = after(
      opened(cell("c01", { source: "a" })),
      { type: "local_source", id: "c01", source: "ab" },
      sourceEvent("c01", "ab"),
      { type: "local_source", id: "c01", source: "abc" },
      { type: "saved" },
    );

    expect(hasUnsavedChanges(state)).toBe(true);
  });

  it("treats a new cell as unsaved, and a freshly opened lab as saved", () => {
    const state = opened(cell("c01"));
    expect(hasUnsavedChanges(state)).toBe(false);
    expect(hasUnsavedChanges(after(state, { ...init([cell("c01"), cell("c02")]), type: "notebook" }))).toBe(true);
  });
});

describe("notice", () => {
  const deleted = after(opened(cell("c01")), { type: "notice", notice: { kind: "cell_deleted" } });

  it("withdraws the offer to undo a deletion at the next change", () => {
    expect(after(deleted, { type: "local_source", id: "c01", source: "x" }).notice).toBeNull();
    expect(after(deleted, sourceEvent("c01", "x", { origin: "tab2" })).notice).toBeNull();
    expect(after(deleted, { ...init([]), type: "notebook" }).notice).toBeNull();
  });

  it("keeps it through events that change nothing in the lab", () => {
    expect(after(deleted, { type: "saved" }, { type: "diagnostics", diagnostics: {} }).notice).toEqual({
      kind: "cell_deleted",
    });
  });
});

describe("other events", () => {
  it("an event of a kind this build does not know leaves the state as it was", () => {
    const state = opened(cell("c01"));
    const fromNewerServer = { type: "something_new", detail: 1 } as unknown as ServerEvent;

    expect(reduce(state, { type: "server", event: fromNewerServer, at: 0 })).toBe(state);
  });

  it("kernel and diagnostics replace what was known", () => {
    const diagnostics = {
      c01: [{ line: 0, column: 0, end_line: 0, end_column: 1, message: "m", code: "F821", severity: "error" as const }],
    };
    const state = after(
      opened(cell("c01")),
      { type: "kernel", status: "failed", message: "The kernel died." },
      { type: "diagnostics", diagnostics },
    );

    expect(state.kernel).toEqual({ status: "failed", message: "The kernel died." });
    expect(state.diagnostics).toBe(diagnostics);
  });

  it("answering an input() request closes its prompt", () => {
    const state = after(
      opened(cell("c01", { status: "running" })),
      { type: "input_request", id: "c01", prompt: "?", password: false },
      { type: "input_answered" },
    );

    expect(state.input).toBeNull();
  });
});

// ---- how long a run has taken, when it began before the page loaded ----

describe("the start of a run that this tab did not see begin", () => {
  const SECOND = 1000;
  /** A lab whose only cell has been running since `startedAt` (seconds, server clock), opened at `openedAt` (ms). */
  const openedMidRun = (startedAt: number, openedAt: number, from = initialState) =>
    reduce(from, {
      type: "server",
      event: init([cell("c01", { status: "running", run_started_at: startedAt })]),
      at: openedAt,
    });

  it("is when the server says it started", () => {
    const state = openedMidRun(100, 160 * SECOND);

    expect(state.cells[0].runStartedAt).toBe(100 * SECOND);
  });

  it("is never in the future, even if the server's clock is ahead", () => {
    const state = openedMidRun(500, 160 * SECOND);

    expect(state.cells[0].runStartedAt).toBe(160 * SECOND);
  });

  it("is corrected once the two clocks have been compared", () => {
    // The browser's clock is an hour ahead of the server's: uncorrected, the run would seem an hour old.
    const hour = 3600 * SECOND;
    const opened = openedMidRun(100, hour + 160 * SECOND);
    expect(opened.cells[0].runStartedAt).toBe(100 * SECOND);

    const compared = reduce(opened, { type: "clock", skew: hour, at: hour + 161 * SECOND });
    expect(compared.cells[0].runStartedAt).toBe(hour + 100 * SECOND);

    // The comparison holds for what comes after it, such as the next reload.
    const reopened = openedMidRun(100, hour + 200 * SECOND, { ...compared, cells: [] });
    expect(reopened.cells[0].runStartedAt).toBe(hour + 100 * SECOND);
  });

  it("stays as it is across later snapshots", () => {
    const opened = openedMidRun(100, 160 * SECOND);
    const later = reduce(opened, {
      type: "server",
      event: { ...init([cell("c01", { status: "running", run_started_at: 100 })]), type: "notebook" },
      at: 300 * SECOND,
    });

    expect(later.cells[0].runStartedAt).toBe(100 * SECOND);
  });

  it("is unknown for a cell that is not running", () => {
    const state = reduce(initialState, {
      type: "server",
      event: init([cell("c01", { run_started_at: 100 })]),
      at: 160 * SECOND,
    });

    expect(state.cells[0].runStartedAt).toBeNull();
  });
});

// ---- an input() call answered in another tab ----

describe("input_answered", () => {
  const asked: ServerEvent = { type: "input_request", id: "c01", prompt: "Name? ", password: false };
  const waiting = () => after(opened(cell("c01", { status: "running" }), cell("c02")), asked);
  const answeredFor = (id: string): Action => ({ type: "server", event: { type: "input_answered", id }, at: 5000 });

  it("closes the prompt, whichever tab gave the answer", () => {
    expect(waiting().input).not.toBeNull();
    expect(reduce(waiting(), answeredFor("c01")).input).toBeNull();
  });

  it("leaves the prompt of another cell alone", () => {
    expect(reduce(waiting(), answeredFor("c02")).input).toEqual({ cellId: "c01", prompt: "Name? ", password: false });
  });
});

// ---- saving that fails ----

describe("a lab that cannot be saved", () => {
  const failed: ServerEvent = { type: "save_failed", message: "The lab could not be saved: disk full" };

  it("keeps the server's explanation until a save succeeds", () => {
    const failing = after(opened(cell("c01")), failed);
    expect(failing.saveProblem).toBe("The lab could not be saved: disk full");

    // More failures, edits and runs do not end it.
    const later = after(failing, { type: "local_source", id: "c01", source: "x = 1" }, failed);
    expect(later.saveProblem).toBe("The lab could not be saved: disk full");

    expect(after(later, { type: "saved" }).saveProblem).toBe("");
  });

  it("takes the state of saving from a snapshot: a tab that connects late is told too", () => {
    const connected = after(initialState, init([cell("c01")], { save_problem: "The lab file was changed." }));
    expect(connected.saveProblem).toBe("The lab file was changed.");

    const cleared = after(connected, { ...init([cell("c01")]), type: "notebook" });
    expect(cleared.saveProblem).toBe("");
  });

  it("offers an update of the handed-out lab until it is merged or put off", () => {
    const update = { version: "abc", restart: false };
    const connected = after(initialState, init([cell("c01")], { lab_update: update }));
    expect(connected.labUpdate).toEqual(update);
    expect(after(connected, { type: "lab_update", lab_update: null }).labUpdate).toBeNull();
  });
});

// ---- output that arrives after its cell has finished ----

describe("output from a cell that is no longer running", () => {
  it("is added like any other: a background thread may print long after the run ended", () => {
    const finished = opened(cell("c01", { status: "idle", executed_source: "start()", run_ok: true }));
    const late: ServerEvent = {
      type: "cell_output",
      id: "c01",
      changes: [{ kind: "append", output: text("stdout", "printed by a thread\n") }],
    };

    const state = after(finished, late);
    expect(state.cells[0].outputs.map((item) => item.output)).toEqual([text("stdout", "printed by a thread\n")]);
    expect(state.cells[0].status).toBe("idle");
  });
});

// ---- typing done while the connection was down ----

describe("typing that outlives a dropped connection", () => {
  const typed = (source: string): Action => ({ type: "local_source", id: "c01", source });
  const sent = (source: string): Action => ({ type: "source_sent", id: "c01", source });
  const reconnectedWith = (source: string) => init([cell("c01", { source })]);

  it("is kept when the server still has the text it was typed on", () => {
    const offline = after(opened(cell("c01", { source: "ab" })), typed("abc"));

    const state = after(offline, reconnectedWith("ab"));
    expect(state.cells[0]).toMatchObject({ source: "abc", serverSource: "ab", unconfirmedSource: true });
  });

  it("is kept when the server took this tab's last edit but its answer was lost on the way", () => {
    // "abc" was sent; the connection dropped before the echo and the answer; "abcd" was typed offline.
    const offline = after(opened(cell("c01", { source: "ab" })), typed("abc"), sent("abc"), typed("abcd"));

    const state = after(offline, reconnectedWith("abc"));
    expect(state.cells[0]).toMatchObject({ source: "abcd", serverSource: "abc", unconfirmedSource: true });
  });

  it("gives way when the server has something else: another tab or the assistant changed the cell", () => {
    const offline = after(opened(cell("c01", { source: "ab" })), typed("abc"), sent("abc"), typed("abcd"));

    const state = after(offline, reconnectedWith("something else"));
    expect(state.cells[0]).toMatchObject({ source: "something else", unconfirmedSource: false, sentSource: null });
  });

  it("does not go by an edit the server has long answered", () => {
    // "abc" was sent and confirmed; later the cell became "xyz" elsewhere, "xyz1" was typed here offline,
    // and the server went back to "abc" (an undo in another tab).
    const confirmed = after(opened(cell("c01", { source: "ab" })), typed("abc"), sent("abc"), {
      type: "confirmed",
      id: "c01",
      field: null,
    });
    const elsewhere = sourceEvent("c01", "xyz", { origin: "another tab" });
    const offline = after(confirmed, elsewhere, typed("xyz1"));

    const state = after(offline, reconnectedWith("abc"));
    expect(state.cells[0]).toMatchObject({ source: "abc", unconfirmedSource: false });
  });
});

// ---- a form whose code does not parse ----

describe("form_broken", () => {
  it("follows the server: set while the form's code has a syntax error, cleared when the cell is no form any more", () => {
    const broken = after(opened(cell("c01")), sourceEvent("c01", "n = (5  # @param", { form_broken: true }));
    expect(broken.cells[0]).toMatchObject({ form: null, form_broken: true });

    const plain = after(broken, sourceEvent("c01", "n = 5"));
    expect(plain.cells[0]).toMatchObject({ form: null, form_broken: false });
  });
});

describe("which Workspace this is", () => {
  it("is taken from the server's first event, with a lab open or not", () => {
    const named = { checkout: "~/user3/aisb", name: "alice" };
    expect(after(initialState, init([], { instance: named })).instance).toEqual(named);
    expect(after(initialState, { type: "no_lab", tab: TAB, instance: named }).instance).toEqual(named);
  });
});
