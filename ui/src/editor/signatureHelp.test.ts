import { python } from "@codemirror/lang-python";
import { ensureSyntaxTree } from "@codemirror/language";
import { EditorState } from "@codemirror/state";
import { describe, expect, it } from "vitest";
import { callAt } from "./signatureHelp";

/** Where callAt finds the call's opening parenthesis, with `|` marking the cursor in `code`. */
function callStart(code: string): number | null {
  const cursor = code.indexOf("|");
  const state = EditorState.create({ doc: code.replace("|", ""), extensions: [python()] });
  ensureSyntaxTree(state, state.doc.length, 1000);
  return callAt(state, cursor);
}

describe("callAt", () => {
  it("finds the call the cursor is inside, closed or still being typed", () => {
    expect(callStart("tool(|)")).toBe(4);
    expect(callStart("tool(1, |)")).toBe(4);
    expect(callStart("x = tool(1, |")).toBe(8);
  });

  it("finds the innermost call, and the outer one again once the inner one is closed", () => {
    expect(callStart("f(g(|), 2)")).toBe(3);
    expect(callStart("f(g(1)|, 2)")).toBe(1);
  });

  it("finds nothing outside a call", () => {
    expect(callStart("tool|(1)")).toBeNull();
    expect(callStart("tool(1)|")).toBeNull();
    expect(callStart("x = [1, |2]")).toBeNull();
  });
});
