import { describe, expect, it } from "vitest";
import { CELL_MENTION_AT_START, nextMentionIndex, splitMentions } from "./mentions";

describe("splitMentions", () => {
  it("separates cell mentions from the text around them", () => {
    expect(splitMentions("Compare cell:c03 with cell:c12, then run it.")).toEqual([
      "Compare ",
      { cell: "c03" },
      " with ",
      { cell: "c12" },
      ", then run it.",
    ]);
  });

  it("handles a mention at either end", () => {
    expect(splitMentions("cell:c07")).toEqual([{ cell: "c07" }]);
    expect(splitMentions("see cell:c07")).toEqual(["see ", { cell: "c07" }]);
  });

  it("leaves text without mentions alone", () => {
    expect(splitMentions("no cells here")).toEqual(["no cells here"]);
    expect(splitMentions("")).toEqual([]);
  });

  it.each(["excell:c07", "cell:7", "cell: c07", "cell:c", "Cell:c07"])("does not take %j for a mention", (text) => {
    expect(splitMentions(text)).toEqual([text]);
  });
});

describe("for the Markdown parser", () => {
  it("finds where the next mention may start", () => {
    expect(nextMentionIndex("look at cell:c07")).toBe(8);
    expect(nextMentionIndex("a spreadsheet cell: c07")).toBeUndefined();
  });

  it("reads the id of a mention at the start, and nothing longer", () => {
    expect(CELL_MENTION_AT_START.exec("cell:c07, which fails")?.[1]).toBe("c07");
    expect(CELL_MENTION_AT_START.exec("cell:c07x")).toBeNull();
    expect(CELL_MENTION_AT_START.exec("the cell:c07")).toBeNull();
  });
});
