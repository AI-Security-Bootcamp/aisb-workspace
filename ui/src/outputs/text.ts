// Which outputs are nothing but text. Only those are cut short when they are
// long (see LongText): a plot, a table or a widget is always shown whole.

import type { Output } from "../protocol";

/**
 * The text of an output that is only text: something printed, or a value with
 * no richer form than its `repr`. Null for every other output.
 */
export function plainTextOf(output: Output): string | null {
  if (output.output_type === "stream") return output.text;
  if (output.output_type === "error") return null;
  const formats = Object.keys(output.data);
  if (formats.length !== 1 || formats[0] !== "text/plain") return null;
  const text = output.data["text/plain"];
  // nbformat allows a text to be stored as a list of its lines.
  if (Array.isArray(text)) return text.join("");
  return typeof text === "string" ? text : null;
}

/** How many lines a text has. A newline at the very end does not start another line. */
export function lineCount(text: string): number {
  if (text === "") return 0;
  const breaks = text.split("\n").length - 1;
  return text.endsWith("\n") ? breaks : breaks + 1;
}
