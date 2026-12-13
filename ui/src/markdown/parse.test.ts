import { describe, expect, it } from "vitest";
import { outlineOf, parseMarkdown } from "./parse";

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
