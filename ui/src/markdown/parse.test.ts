import { describe, expect, it } from "vitest";
import { outlineOf, parseMarkdown, ratingsOf } from "./parse";

describe("outlineOf", () => {
  it("lists headings down to level 3, as plain text with an id each", () => {
    const source =
      "# Day 2\n\ntext\n\n## Exercise 2.1: `roc_curve` and **AUC**\n\n### See [the docs](https://x.y)\n\n#### Too deep";
    expect(outlineOf(source)).toEqual([
      { level: 1, text: "Day 2", id: "day-2" },
      { level: 2, text: "Exercise 2.1: roc_curve and AUC", id: "exercise-21-roc_curve-and-auc" },
      { level: 3, text: "See the docs", id: "see-the-docs" },
    ]);
  });

  it("gives repeated headings distinct ids", () => {
    expect(outlineOf("## Summary\n\n## Summary\n\n## Summary").map((heading) => heading.id)).toEqual([
      "summary",
      "summary-1",
      "summary-2",
    ]);
  });

  it("does not take a # line inside a code block for a heading", () => {
    expect(outlineOf("```python\n# a comment\n```\n\n## Real heading")).toEqual([
      { level: 2, text: "Real heading", id: "real-heading" },
    ]);
  });
});

describe("parseMarkdown", () => {
  it("sets LaTeX aside so Markdown cannot mangle it", () => {
    const { math, tokens } = parseMarkdown("The rate $a_i * b_i$ and\n\n$$\\sum_i x_i$$");
    expect(math).toEqual(["$a_i * b_i$", "$$\\sum_i x_i$$"]);
    expect(JSON.stringify(tokens)).not.toContain("a_i");
  });

  it("leaves dollar signs in code alone", () => {
    expect(parseMarkdown("Run `echo $HOME` and `echo $PATH`.").math).toEqual([]);
  });

  it("shows a heading's math in the outline as it was written", () => {
    expect(outlineOf("## Bound on $\\epsilon$")[0].text).toBe("Bound on $\\epsilon$");
  });
});

describe("ratingsOf", () => {
  it("reads an exercise's difficulty and importance", () => {
    expect(ratingsOf("**Difficulty**: 2/5\n**Importance**: 4/5")).toEqual([
      { label: "Difficulty", value: 2, outOf: 5 },
      { label: "Importance", value: 4, outOf: 5 },
    ]);
  });

  it("allows one rating alone, blank lines and loose spacing", () => {
    expect(ratingsOf("**Difficulty**:3 / 5\n\n")).toEqual([{ label: "Difficulty", value: 3, outOf: 5 }]);
  });

  it("is not for any other quote", () => {
    expect(ratingsOf("**Learning Objectives**\n- Understand monitors")).toBeNull();
    expect(ratingsOf("**Difficulty**: 2/5\nThis one is long.")).toBeNull();
    expect(ratingsOf("**Note**: run the setup cell first")).toBeNull();
    expect(ratingsOf("")).toBeNull();
  });
});
