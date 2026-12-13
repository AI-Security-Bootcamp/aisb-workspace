import type { FieldValue } from "../protocol";

/**
 * Which of a dropdown's choices stands for `value`; null if the code holds a
 * value that is not among them.
 *
 * The choices are always text, but the value of `n = 5  # @param [1, 5, 10]`
 * is a number, and Python writes the float 1.0 as "1.0" where JavaScript says
 * "1": so a number is matched by what it is worth, not by how it is spelled.
 */
export function chosenOption(value: FieldValue, options: readonly string[]): string | null {
  const text = String(value);
  if (options.includes(text)) return text;
  if (typeof value !== "number") return null;
  return options.find((option) => option.trim() !== "" && Number(option) === value) ?? null;
}
