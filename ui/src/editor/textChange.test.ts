import { describe, expect, it } from "vitest";
import { changedRange } from "./textChange";

function apply(before: string, change: { from: number; to: number; insert: string }): string {
  return before.slice(0, change.from) + change.insert + before.slice(change.to);
}

describe("changedRange", () => {
  it.each([
    ["x = 1\ny = 2\n", "x = 1\ny = 20\n"],
    ["abc", "abc"],
    ["", "new text"],
    ["old text", ""],
    ["aaa", "aa"], // repeated characters: the shared ends must not overlap
    ["ab", "aab"],
    ["one\ntwo\nthree", "one\nthree"],
  ])("turns %j into %j", (before, after) => {
    expect(apply(before, changedRange(before, after))).toBe(after);
  });

  it("touches only the part that differs, so a cursor elsewhere stays put", () => {
    expect(changedRange("threshold = 0.5  # @param", "threshold = 0.25  # @param")).toEqual({
      from: 14,
      to: 14,
      insert: "2",
    });
  });
});
