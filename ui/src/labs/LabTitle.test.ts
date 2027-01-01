import { describe, expect, it } from "vitest";
import { splitCopyNumber } from "./LabTitle";

describe("splitCopyNumber", () => {
  it("separates a copy's number, to keep it in view", () => {
    expect(splitCopyNumber("Day 2 — Monitoring (2)")).toEqual(["Day 2 — Monitoring", " (2)"]);
    expect(splitCopyNumber("Monitoring (12)")).toEqual(["Monitoring", " (12)"]);
  });

  it("leaves other titles whole, brackets included", () => {
    expect(splitCopyNumber("Monitoring")).toEqual(["Monitoring", ""]);
    expect(splitCopyNumber("Control (part 2)")).toEqual(["Control (part 2)", ""]);
    expect(splitCopyNumber("(2)")).toEqual(["(2)", ""]);
  });
});
