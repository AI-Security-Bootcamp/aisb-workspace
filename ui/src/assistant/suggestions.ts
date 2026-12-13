// The questions offered next to a cell. They are few on purpose, and each asks
// for understanding (why, what, a hint, a review), never for the work to be done.

import { stripAnsi } from "../ansi";
import { runStateOf } from "../cells/runState";
import type { CellState } from "../store";

export const WHY_DID_THIS_FAIL = "Why did this fail?";
export const WHAT_IS_THIS_TEST_CHECKING = "What is this test checking?";
export const HINT_NOT_SOLUTION = "I'm stuck: give me a hint, not the solution.";
export const REVIEW_MY_SOLUTION = "Review my solution: what weakness or edge case did I miss?";
export const CHECK_MY_UNDERSTANDING = "Ask me a few questions to check my understanding.";

type SuggestionFacts = Pick<
  CellState,
  "cell_type" | "status" | "source" | "executed_source" | "run_ok" | "options" | "outputs" | "outputs_are_old"
>;

/**
 * The questions worth offering for a cell as it stands, in the order to show them:
 * those that fit how its last run went, then the ones the lab's author wrote for it.
 */
export function suggestionsFor(cell: SuggestionFacts): string[] {
  if (cell.cell_type !== "code") return [];
  const isExercise = typeof cell.options.exercise === "string";
  // "error" and "ok" hold only while the code is still what ran: after an edit, the run says nothing.
  const lastRun = runStateOf(cell);
  // An error kept from an earlier session is as much worth asking about: the assistant can read it too.
  const failedEarlier = cell.outputs_are_old && cell.outputs.some(({ output }) => output.output_type === "error");

  const suggestions: string[] = [];
  if (lastRun === "error" || (lastRun === "not_run" && failedEarlier)) {
    suggestions.push(WHY_DID_THIS_FAIL);
    if (failedInATest(cell.outputs)) suggestions.push(WHAT_IS_THIS_TEST_CHECKING);
    if (isExercise) suggestions.push(HINT_NOT_SOLUTION);
  } else if (lastRun === "ok" && isExercise) {
    suggestions.push(REVIEW_MY_SOLUTION, CHECK_MY_UNDERSTANDING);
  }
  for (const prompt of authorPrompts(cell.options.prompts)) {
    if (!suggestions.includes(prompt)) suggestions.push(prompt);
  }
  return suggestions;
}

/** Whether an error came from a test: an assertion, or a frame in a `*_test.py` file or a `test_*` function. */
function failedInATest(outputs: SuggestionFacts["outputs"]): boolean {
  return outputs.some(({ output }) => {
    if (output.output_type !== "error") return false;
    if (output.ename === "AssertionError") return true;
    const traceback = stripAnsi(output.traceback.join("\n"));
    return /_test\.py\b/.test(traceback) || /\bin test_\w+/.test(traceback);
  });
}

/** `prompts=[...]` on the cell's marker line, ignoring anything that is not a question in words. */
function authorPrompts(prompts: unknown): string[] {
  if (!Array.isArray(prompts)) return [];
  return prompts.filter((prompt): prompt is string => typeof prompt === "string" && prompt.trim() !== "");
}
