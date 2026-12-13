import { describe, expect, it } from "vitest";
import type { Output } from "../protocol";
import { lineCount, plainTextOf } from "./text";

const display = (data: Record<string, unknown>): Output => ({ output_type: "display_data", data, metadata: {} });
const result = (data: Record<string, unknown>): Output => ({ output_type: "execute_result", data, metadata: {} });

describe("plainTextOf", () => {
  it("gives what was printed", () => {
    expect(plainTextOf({ output_type: "stream", name: "stdout", text: "epoch 1\nepoch 2\n" })).toBe(
      "epoch 1\nepoch 2\n",
    );
    expect(plainTextOf({ output_type: "stream", name: "stderr", text: "warning" })).toBe("warning");
  });

  it("gives a value that has no richer form than text", () => {
    expect(plainTextOf(display({ "text/plain": "[1, 2, 3]" }))).toBe("[1, 2, 3]");
    expect(plainTextOf(result({ "text/plain": "42" }))).toBe("42");
  });

  it("joins a text stored as a list of lines", () => {
    expect(plainTextOf(display({ "text/plain": ["a\n", "b"] }))).toBe("a\nb");
  });

  it("is not for tables, plots, HTML or widgets, even though they carry a text stand-in", () => {
    expect(plainTextOf(display({ "text/plain": "<DataFrame>", "text/html": "<table></table>" }))).toBeNull();
    expect(plainTextOf(display({ "text/plain": "<Figure>", "image/png": "iVBOR" }))).toBeNull();
    expect(
      plainTextOf(display({ "text/plain": "IntSlider()", "application/vnd.jupyter.widget-view+json": {} })),
    ).toBeNull();
    expect(plainTextOf(display({ "text/html": "<b>done</b>" }))).toBeNull();
  });

  it("is not for errors, which have a display of their own", () => {
    expect(plainTextOf({ output_type: "error", ename: "ValueError", evalue: "no", traceback: ["a", "b"] })).toBeNull();
  });
});

describe("lineCount", () => {
  it("counts lines, not newline characters", () => {
    expect(lineCount("")).toBe(0);
    expect(lineCount("one")).toBe(1);
    expect(lineCount("one\n")).toBe(1);
    expect(lineCount("one\ntwo")).toBe(2);
    expect(lineCount("one\n\nthree\n")).toBe(3);
  });
});
