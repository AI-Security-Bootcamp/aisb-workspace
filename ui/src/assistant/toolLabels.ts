// The activity trail: one readable line per tool call the assistant makes, so
// the participant can follow what it did ("Edited c07", "Ran c07 — failed").

import type { ToolChatItem } from "../protocol";
import type { IconName } from "../ui/Icon";

/** A piece of a label: plain words, a cell (shown as a chip that leads to it), or a bit of code. */
export type LabelPart = string | { cell: string } | { code: string };

export interface ToolDescription {
  icon: IconName;
  label: LabelPart[];
  /** How the call ended, if not well: shown after the label. */
  outcome: "failed" | "stopped" | null;
}

const SHOWN_COMMAND_CHARS = 60;
const SHOWN_URL_CHARS = 50;

export function describeTool(item: ToolChatItem): ToolDescription {
  const { icon, label } = iconAndLabel(item);
  const outcome = item.status === "error" ? "failed" : item.status === "cancelled" ? "stopped" : null;
  return { icon, label, outcome };
}

/** The assistant's subagents: only how many there are, not what each of them does. */
export function describeSubagents(calls: ToolChatItem[]): string {
  const running = calls.filter((call) => call.status === "running").length;
  const count = running || calls.length;
  const subagents = count === 1 ? "1 subagent" : `${count} subagents`;
  return running > 0 ? `${subagents} running` : `Used ${subagents}`;
}

function iconAndLabel(item: ToolChatItem): Pick<ToolDescription, "icon" | "label"> {
  const input = item.input;
  const running = item.status === "running";
  const cells = cellIds(input);
  const cell = cells.length > 0 ? cellList(cells) : ["a cell"];

  switch (item.name) {
    // ---- the notebook tools (assistant/tools.py) ----
    case "list_cells":
      return { icon: "eye", label: [running ? "Looking over the notebook" : "Looked over the notebook"] };
    case "read_cells":
      // Without ids the call reads everything; but while it is being written, the ids are simply not there yet.
      if (cells.length === 0) return { icon: "eye", label: [running ? "Reading cells" : "Read the whole notebook"] };
      return { icon: "eye", label: [running ? "Reading " : "Read ", cells.length > 1 ? "cells " : "cell ", ...cell] };
    case "edit_cell":
    case "replace_in_cell":
      return { icon: "pencil", label: [running ? "Editing " : "Edited ", ...cell] };
    case "set_form_field":
      return { icon: "pencil", label: [running ? "Setting " : "Set ", text(input.name) || "a field", " in ", ...cell] };
    case "insert_cell": {
      // The new cell's id is only known from the result: "Inserted c19."
      const added = /^Inserted (c\d+)/.exec(item.result ?? "")?.[1];
      return {
        icon: "plus",
        label: added ? ["Added ", { cell: added }] : [running ? "Adding a cell" : "Added a cell"],
      };
    }
    case "delete_cell":
      // No chip: the cell is gone, so there is nowhere to lead.
      return { icon: "trash", label: [running ? "Deleting " : "Deleted ", cells.join(", ") || "a cell"] };
    case "run_cells":
      return {
        icon: "play",
        label: [running ? "Running " : "Ran ", ...(cells.length > 0 ? cellList(cells) : ["cells"])],
      };
    case "show_view":
      return {
        icon: "chart",
        label: [running ? "Adding a page" : "Added a page", text(input.title) && `: ${text(input.title)}`],
      };
    case "start_server":
      return {
        icon: "chart",
        label: [running ? "Starting a server" : "Started a server", text(input.title) && `: ${text(input.title)}`],
      };
    case "stop_server":
      return { icon: "stop", label: [running ? "Stopping a server" : "Stopped a server"] };
    case "restart_kernel":
      return { icon: "restart", label: [running ? "Restarting Python" : "Restarted Python"] };

    // ---- Claude Code's own tools ----
    case "Read":
      return { icon: "file", label: [running ? "Reading " : "Read ", shortPath(text(input.file_path)) || "a file"] };
    case "Edit":
      return { icon: "pencil", label: [running ? "Editing file " : "Edited file ", shortPath(text(input.file_path))] };
    case "Write":
      return { icon: "pencil", label: [running ? "Writing file " : "Wrote file ", shortPath(text(input.file_path))] };
    case "Grep":
      return {
        icon: "search",
        label: [running ? "Searching files for " : "Searched files for ", quoted(input.pattern)],
      };
    case "Glob":
      return {
        icon: "search",
        label: [running ? "Listing files matching " : "Listed files matching ", text(input.pattern) || "*"],
      };
    case "Bash": {
      const command = shorten(text(input.command).trim().split("\n")[0], SHOWN_COMMAND_CHARS);
      const verb = running ? "Running a shell command" : "Ran a shell command";
      return { icon: "terminal", label: command ? [`${verb}: `, { code: command }] : [verb] };
    }
    case "TaskStop":
      return { icon: "stop", label: [running ? "Stopping a background task" : "Stopped a background task"] };
    case "WebSearch":
      return {
        icon: "globe",
        label: [running ? "Searching the web for " : "Searched the web for ", quoted(input.query)],
      };
    case "WebFetch":
      return { icon: "globe", label: [running ? "Fetching " : "Fetched ", shortUrl(text(input.url)) || "a web page"] };
    default:
      return { icon: "sparkle", label: [running ? `Using ${item.name}` : `Used ${item.name}`] };
  }
}

/** The cells a notebook tool was pointed at. */
function cellIds(input: Record<string, unknown>): string[] {
  if (Array.isArray(input.cell_ids)) return input.cell_ids.filter((id): id is string => typeof id === "string");
  return typeof input.cell_id === "string" ? [input.cell_id] : [];
}

/** Cells as chips with commas between them. */
function cellList(ids: string[]): LabelPart[] {
  return ids.flatMap((id, index): LabelPart[] => (index === 0 ? [{ cell: id }] : [", ", { cell: id }]));
}

/** A tool argument as text; the input is still empty while the model is writing the call. */
function text(value: unknown): string {
  return typeof value === "string" ? value : "";
}

function quoted(value: unknown): string {
  return `“${shorten(text(value), SHOWN_COMMAND_CHARS)}”`;
}

function shorten(value: string, limit: number): string {
  return value.length > limit ? `${value.slice(0, limit - 1)}…` : value;
}

/** The end of a path, which is the part that says which file it is: `day2_utils/monitoring.py`. */
function shortPath(path: string): string {
  return path.split("/").filter(Boolean).slice(-2).join("/");
}

/** A web address without its scheme: `example.com/docs/page`. */
function shortUrl(url: string): string {
  return shorten(url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, ""), SHOWN_URL_CHARS);
}
