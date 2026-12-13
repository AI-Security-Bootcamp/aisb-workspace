import { describe, expect, it } from "vitest";
import { classifyLink, isRelativePath, parseLineAnchor } from "./links";

describe("classifyLink", () => {
  it.each([
    "https://example.com/a.py#L3",
    "http://example.com",
    "mailto:someone@example.com",
    "//cdn.example.com/x.py",
  ])("leaves %s to the browser", (href) => {
    expect(classifyLink(href)).toEqual({ kind: "external" });
  });

  it("treats #anchors as places on the page", () => {
    expect(classifyLink("#exercise-2%3A-roc")).toEqual({ kind: "anchor", id: "exercise-2:-roc" });
  });

  it("opens a local file in the viewer", () => {
    expect(classifyLink("day2_utils/monitor_prompt.py")).toEqual({
      kind: "file",
      path: "day2_utils/monitor_prompt.py",
      line: null,
      endLine: null,
    });
  });

  it("honours a line anchor on a local file", () => {
    expect(classifyLink("day2_utils/monitor_prompt.py#L75")).toMatchObject({ kind: "file", line: 75, endLine: null });
  });

  it("decodes the path and drops a query string", () => {
    expect(classifyLink("my%20notes/read%20me.md?raw=1#L2")).toMatchObject({ path: "my notes/read me.md", line: 2 });
  });

  it("keeps a path with a stray percent sign as written", () => {
    expect(classifyLink("100%.txt")).toMatchObject({ kind: "file", path: "100%.txt" });
  });

  it.each(["resources/plot.png", "figures/Diagram.SVG", "paper.pdf"])(
    "does not open %s, which is not text, in the viewer",
    (href) => {
      expect(classifyLink(href)).toEqual({ kind: "asset", path: href });
    },
  );
});

describe("parseLineAnchor", () => {
  it.each([
    ["L75", { line: 75, endLine: null }],
    ["L10-L20", { line: 10, endLine: 20 }],
    ["L10-20", { line: 10, endLine: 20 }],
    ["L20-L10", { line: 20, endLine: 20 }], // a range written backwards: just the first line
  ])("reads %s", (fragment, expected) => {
    expect(parseLineAnchor(fragment)).toEqual(expected);
  });

  it.each(["", "section-2", "L", "l75", "L7x"])("ignores %j, which is not a line anchor", (fragment) => {
    expect(parseLineAnchor(fragment)).toEqual({ line: null, endLine: null });
  });
});

describe("isRelativePath", () => {
  it("is true only for paths relative to the lab's folder", () => {
    expect(isRelativePath("resources/plot.png")).toBe(true);
    expect(isRelativePath("/files/resources/plot.png")).toBe(false);
    expect(isRelativePath("https://example.com/plot.png")).toBe(false);
    expect(isRelativePath("data:image/png;base64,AAAA")).toBe(false);
    expect(isRelativePath("#top")).toBe(false);
    expect(isRelativePath("")).toBe(false);
  });
});
