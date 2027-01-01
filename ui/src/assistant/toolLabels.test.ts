import { describe, expect, it } from "vitest";
import type { ToolChatItem } from "../protocol";
import { describeSubagents, describeTool, type ToolDescription } from "./toolLabels";

function call(name: string, input: Record<string, unknown> = {}, fields: Partial<ToolChatItem> = {}): ToolChatItem {
  return { id: "m1", kind: "tool", name, input, status: "ok", ...fields };
}

/** A description as one line of text: "Ran c07 — failed". */
function labelText({ label, outcome }: Pick<ToolDescription, "label" | "outcome">): string {
  const text = label.map((part) => (typeof part === "string" ? part : "cell" in part ? part.cell : part.code)).join("");
  return outcome ? `${text} — ${outcome}` : text;
}

const label = (item: ToolChatItem) => labelText(describeTool(item));

describe("notebook tools", () => {
  it.each([
    [call("list_cells"), "Looked over the notebook"],
    [call("read_cells", { cell_ids: ["c03", "c04"] }), "Read cells c03, c04"],
    [call("read_cells", { cell_ids: ["c03"] }), "Read cell c03"],
    [call("read_cells"), "Read the whole notebook"],
    [call("edit_cell", { cell_id: "c07", source: "x = 1" }), "Edited c07"],
    [call("replace_in_cell", { cell_id: "c07", old_text: "a", new_text: "b" }), "Edited c07"],
    [
      call("set_form_field", { cell_id: "c14", name: "MONITOR_INSTRUCTIONS", value: "Be strict." }),
      "Set MONITOR_INSTRUCTIONS in c14",
    ],
    [call("insert_cell", { source: "print(1)" }, { result: "Inserted c19." }), "Added c19"],
    [call("delete_cell", { cell_id: "c19" }), "Deleted c19"],
    [call("show_view", { name: "roc", title: "ROC curves" }), "Added a page: ROC curves"],
    [call("start_server", { name: "live", title: "Live scores", command: "x" }), "Started a server: Live scores"],
    [call("stop_server", { name: "live" }), "Stopped a server"],
    [call("run_cells", { cell_ids: ["c07"] }), "Ran c07"],
    [call("restart_kernel"), "Restarted Python"],
  ])("%#: says what was done", (item, expected) => {
    expect(label(item)).toBe(expected);
  });

  it("makes the cells of a call into chips, except a cell that was deleted", () => {
    expect(describeTool(call("run_cells", { cell_ids: ["c07", "c08"] })).label).toEqual([
      "Ran ",
      { cell: "c07" },
      ", ",
      { cell: "c08" },
    ]);
    expect(describeTool(call("delete_cell", { cell_id: "c19" })).label).toEqual(["Deleted ", "c19"]);
  });
});

describe("Claude Code's own tools", () => {
  it.each([
    [
      call("Read", { file_path: "/home/me/aisb/2.2-monitoring/day2_utils/monitoring.py" }),
      "Read day2_utils/monitoring.py",
    ],
    [call("Bash", { command: "git status\ngit diff" }), "Ran a shell command: git status"],
    [call("TaskStop", { task_id: "b1" }), "Stopped a background task"],
    [call("WebSearch", { query: "ROC curve" }), "Searched the web for “ROC curve”"],
    [call("WebFetch", { url: "https://www.example.com/docs/roc/" }), "Fetched example.com/docs/roc"],
    [call("Grep", { pattern: "def roc_curve" }), "Searched files for “def roc_curve”"],
    [call("Glob", { pattern: "**/*_test.py" }), "Listed files matching **/*_test.py"],
    [call("Edit", { file_path: "/lab/notes.md" }), "Edited file lab/notes.md"],
    [call("Write", { file_path: "/lab/scratch/try.py" }), "Wrote file scratch/try.py"],
  ])("%#: says what was done", (item, expected) => {
    expect(label(item)).toBe(expected);
  });

  it("shows a command as code, cut to a readable length", () => {
    const parts = describeTool(call("Bash", { command: `python -c "${"x".repeat(200)}"` })).label;
    expect(parts[1]).toEqual({ code: expect.stringMatching(/^python -c "x+…$/) });
    expect(labelText({ label: parts, outcome: null }).length).toBeLessThan(90);
  });

  it("names a tool it has no words for", () => {
    expect(label(call("TodoWrite"))).toBe("Used TodoWrite");
  });
});

describe("the state of a call", () => {
  it("speaks in the present while the call is running", () => {
    expect(label(call("run_cells", { cell_ids: ["c07"] }, { status: "running" }))).toBe("Running c07");
    expect(label(call("Read", { file_path: "/lab/a.py" }, { status: "running" }))).toBe("Reading lab/a.py");
  });

  it("has something to say before the model has written the arguments", () => {
    expect(label(call("run_cells", {}, { status: "running" }))).toBe("Running cells");
    expect(label(call("edit_cell", {}, { status: "running" }))).toBe("Editing a cell");
    expect(label(call("Bash", {}, { status: "running" }))).toBe("Running a shell command");
    expect(label(call("insert_cell", {}, { status: "running" }))).toBe("Adding a cell");
  });

  it("says when a call failed or was stopped", () => {
    expect(label(call("run_cells", { cell_ids: ["c07"] }, { status: "error" }))).toBe("Ran c07 — failed");
    expect(label(call("run_cells", { cell_ids: ["c07"] }, { status: "cancelled" }))).toBe("Ran c07 — stopped");
    expect(describeTool(call("edit_cell", { cell_id: "c07" })).outcome).toBeNull();
  });
});

describe("subagents", () => {
  const running = call("Agent", {}, { status: "running" });
  const done = call("Agent");

  it.each([
    [[running], "1 subagent running"],
    [[running, done, running], "2 subagents running"],
    [[done], "Used 1 subagent"],
    [[done, call("Agent", {}, { status: "cancelled" })], "Used 2 subagents"],
  ])("says how many are running, or were used", (calls, expected) => {
    expect(describeSubagents(calls)).toBe(expected);
  });
});
