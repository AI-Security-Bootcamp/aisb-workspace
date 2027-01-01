import { describe, expect, it } from "vitest";
import type { CellState } from "../store";
import { outlineOfNotebook } from "./OutlineMenu";

const cell = (id: string, fields: Partial<CellState>) =>
  ({
    id,
    cell_type: "code",
    options: {},
    source: "",
    has_run: false,
    worked_source: null,

    ...fields,
  }) as CellState;
const text = (id: string, source: string) => cell(id, { cell_type: "markdown", source });
const ran = (id: string) => cell(id, { source: "x", has_run: true, worked_source: "x" });

describe("outlineOfNotebook", () => {
  it("gives an exercise the progress of the cells up to the next heading at its level", () => {
    const outline = outlineOfNotebook([
      text("c1", "# Lab\n\n## Setup"),
      cell("c2", { source: "setup()" }),
      text("c3", "### Exercise 1.1.1: First"),
      ran("c4"),
      text("c5", "### Exercise 1.1.2: Second"),
      cell("c6", { source: "y" }),
      text("c7", "## Summary"),
      ran("c8"),
    ]);

    expect(outline.map(({ text, progress }) => [text, progress])).toEqual([
      ["Lab", null],
      ["Setup", null],
      ["Exercise 1.1.1: First", "done"],
      ["Exercise 1.1.2: Second", "not_started"],
      ["Summary", null],
    ]);
  });
});
