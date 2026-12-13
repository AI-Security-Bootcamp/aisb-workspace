import { describe, expect, it } from "vitest";
import { type DiffHunk, diffLines } from "./diff";

/** A hunk as text: one line each, prefixed like a patch, with changed words in [brackets]. */
function show(hunks: DiffHunk[]): string[][] {
  const prefix = { context: " ", added: "+", removed: "-" };
  return hunks.map((hunk) =>
    hunk.map(
      (line) =>
        prefix[line.kind] +
        line.segments.map((segment) => (segment.changed ? `[${segment.text}]` : segment.text)).join(""),
    ),
  );
}

describe("diffLines", () => {
  it("shows added and removed lines with a little context", () => {
    const before = "def f(x):\n    # TODO\n    pass\n\n\nprint(f(1))";
    const after = "def f(x):\n    total = x + 1\n    return total\n\n\nprint(f(1))";

    expect(show(diffLines(before, after))).toEqual([
      [" def f(x):", "-    # TODO", "-    pass", "+    total = x + 1", "+    return total", " ", " "],
    ]);
  });

  it("marks the words that changed in a line that was rewritten", () => {
    expect(show(diffLines('model = "small"  # the monitor', 'model = "large"  # the monitor'))).toEqual([
      ['-model = "[small]"  # the monitor', '+model = "[large]"  # the monitor'],
    ]);
  });

  it("does not hunt for shared words between lines that have little in common", () => {
    const [hunk] = diffLines("    pass", "    return sum(scores) / len(scores)");

    expect(hunk.every((line) => line.segments.every((segment) => !segment.changed))).toBe(true);
  });

  it("keeps distant changes in separate hunks", () => {
    const lines = Array.from({ length: 12 }, (_, index) => `line ${index}`);
    const edited = lines.with(1, "first change").with(10, "second change");

    expect(diffLines(lines.join("\n"), edited.join("\n"))).toHaveLength(2);
  });

  it("has nothing to show for identical text", () => {
    expect(diffLines("x = 1", "x = 1")).toEqual([]);
    expect(diffLines("", "")).toEqual([]);
  });

  it("shows only additions for text written into an empty cell, and only removals for a cell emptied", () => {
    expect(show(diffLines("", "x = 1\ny = 2"))).toEqual([["+x = 1", "+y = 2"]]);
    expect(show(diffLines("x = 1\ny = 2", ""))).toEqual([["-x = 1", "-y = 2"]]);
  });
});
