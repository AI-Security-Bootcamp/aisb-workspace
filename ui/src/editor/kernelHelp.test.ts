import { python } from "@codemirror/lang-python";
import { EditorState } from "@codemirror/state";
import { describe, expect, it } from "vitest";
import { completesUnasked, inCommentOrString, wantsKernelMatches } from "./kernelHelp";

/** An editor state holding `code` with the cursor where `|` is, and that position. */
function at(code: string): [EditorState, number] {
  const position = code.indexOf("|");
  const doc = code.replace("|", "");
  return [EditorState.create({ doc, extensions: [python()] }), position];
}

describe("inCommentOrString", () => {
  it.each([
    ["a comment", "x = 1  # compute the mean|"],
    ["a comment on its own line", "import os\n# before-drop|\nprint(1)"],
    ["a string", 'name = "base|line"'],
    ["a string that is still being typed", 'name = "unterminated wor|'],
    ["a docstring", 'def f():\n    """Return the mea|n."""'],
    ["the text of an f-string", 'f"total|: {count}"'],
  ])("is true in %s", (_, code) => {
    expect(inCommentOrString(...at(code))).toBe(true);
  });

  it.each([
    ["a name", "import os\nos.pa|"],
    ["the braces of an f-string", 'f"total: {coun|}"'],
    ["code after a string", 'print("x").uppe|'],
    ["code before a comment", "valu|  # the value"],
    ["an empty cell", "|"],
  ])("is false in %s", (_, code) => {
    expect(inCommentOrString(...at(code))).toBe(false);
  });
});

describe("completesUnasked", () => {
  it("offers suggestions while a name or an attribute is typed", () => {
    expect(completesUnasked(...at("import os\nos.pa|"))).toBe(true);
    expect(completesUnasked(...at("import os\nos.|"))).toBe(true);
    expect(completesUnasked(...at('f"{os.pa|}"'))).toBe(true);
  });

  it("stays out of the way in comments and strings", () => {
    expect(completesUnasked(...at("# compute the mean|"))).toBe(false);
    expect(completesUnasked(...at('label = "the mean|"'))).toBe(false);
  });

  it("does not come up after a space, a bracket or at the start of a line", () => {
    expect(completesUnasked(...at("x = |"))).toBe(false);
    expect(completesUnasked(...at("print(|"))).toBe(false);
    expect(completesUnasked(...at("|"))).toBe(false);
  });
});

describe("wantsKernelMatches", () => {
  const [afterName, namePosition] = at("import os\nos.pa|");
  const [afterDot, dotPosition] = at("import os\nos.|");
  const [afterNumber, numberPosition] = at("x = 12|");

  it("takes matches that complete what was typed", () => {
    expect(wantsKernelMatches(afterName, namePosition, namePosition - 2, false)).toBe(true);
  });

  it("takes the full list after a dot", () => {
    expect(wantsKernelMatches(afterDot, dotPosition, dotPosition, false)).toBe(true);
  });

  it("drops a list of every name there is, unless it was asked for", () => {
    expect(wantsKernelMatches(afterNumber, numberPosition, numberPosition, false)).toBe(false);
    expect(wantsKernelMatches(afterNumber, numberPosition, numberPosition, true)).toBe(true);
  });
});
