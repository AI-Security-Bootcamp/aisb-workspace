// How far the participant is with each exercise of the lab, for the marks in the outline.

import type { CellState } from "../store";

export type Progress = "not_started" | "started" | "done";

type ProgressFacts = Pick<CellState, "cell_type" | "options" | "source" | "has_run" | "worked_source">;

/** A call of a test function, as the labs make it: on a line of its own. */
const TEST_CALL = /^test_\w+\s*\(/m;

/** Whether a heading opens an exercise: "Exercise 2.2.1: Write a monitor". */
export function isExercise(heading: string): boolean {
  return /^Exercise\s+\d/.test(heading);
}

/**
 * The progress of an exercise, from the cells in its section; null if there is nothing to do in it.
 *
 * What counts is where participants answer: exercise cells, cells that call a test, and boxes for a
 * written answer. A failing test ends its cell with an error, so a cell that worked has passed its
 * tests. An exercise without any of these is done once all of its code has run.
 */
export function progressOf(section: readonly ProgressFacts[]): Progress | null {
  const code = section.filter((cell) => cell.cell_type === "code");
  const answers = section.filter((cell) =>
    cell.cell_type === "code"
      ? cell.options.exercise !== undefined || TEST_CALL.test(cell.source)
      : cell.options.editable === true,
  );
  const todo = answers.length > 0 ? answers : code;
  if (todo.length === 0) return null;
  if (todo.every(isFinished)) return "done";
  return [...todo, ...code].some(isTouched) ? "started" : "not_started";
}

function isFinished(cell: ProgressFacts): boolean {
  return cell.cell_type === "code" ? cell.worked_source === cell.source : cell.source.trim() !== "";
}

function isTouched(cell: ProgressFacts): boolean {
  return cell.cell_type === "code" ? cell.has_run : isFinished(cell);
}
