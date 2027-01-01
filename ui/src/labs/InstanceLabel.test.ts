import { describe, expect, it } from "vitest";
import { instanceText, shortPath } from "./InstanceLabel";

describe("the label that says which Workspace this is", () => {
  it("is the checkout, and the name of a Workspace started with --name", () => {
    expect(instanceText({ checkout: "~/aisb", name: "" })).toBe("~/aisb");
    expect(instanceText({ checkout: "~/user3/aisb", name: "alice" })).toBe("~/user3/aisb · alice");
  });
});

describe("a long checkout path in the top bar", () => {
  it("is shortened from its start, so the folders that tell checkouts apart stay", () => {
    expect(shortPath("~/user3/aisb")).toBe("~/user3/aisb");
    const shown = shortPath("/home/user/courses/bootcamp/user17/aisb");
    expect(shown.startsWith("…") && shown.endsWith("/user17/aisb")).toBe(true);
    expect(shown.length).toBe(24);
  });
});
