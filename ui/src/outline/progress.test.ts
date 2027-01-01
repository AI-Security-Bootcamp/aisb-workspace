import { describe, expect, it } from "vitest";
import { isExercise, progressOf } from "./progress";

type Section = Parameters<typeof progressOf>[0];
type Facts = Section[number];

const code = (source: string, fields: Partial<Facts> = {}): Facts => ({
  cell_type: "code",
  options: {},
  source,
  has_run: false,
  worked_source: null,
  ...fields,
});
const worked = (source: string, fields: Partial<Facts> = {}) =>
  code(source, { has_run: true, worked_source: source, ...fields });
const answerBox = (source: string): Facts => ({ ...code(source), cell_type: "markdown", options: { editable: true } });
const instructions: Facts = { ...code("Read this."), cell_type: "markdown" };

const ANSWER = "def solve(): ...\n\ntest_solve(solve)";

describe("isExercise", () => {
  it("goes by the heading", () => {
    expect(isExercise("Exercise 2.2.3 (Optional): Chain of thought")).toBe(true);
    expect(isExercise("Setup")).toBe(false);
    expect(isExercise("Exercises for later")).toBe(false);
  });
});

describe("progressOf", () => {
  it("is done once the answers and tests worked, whatever other code was left out", () => {
    const answer = worked(ANSWER, { options: { exercise: "solve" } });
    expect(progressOf([code("setup()"), answer, code("plot()")])).toBe("done");
  });

  it("is started when only some of it worked, or a test failed", () => {
    expect(progressOf([worked("setup()"), code(ANSWER)])).toBe("started");
    expect(progressOf([code(ANSWER, { has_run: true })])).toBe("started");
    expect(progressOf([worked("prompt = 'x'", { options: { exercise: "prompt" } }), code(ANSWER)])).toBe("started");
  });

  it("goes back to started when an answer that worked is edited", () => {
    expect(progressOf([worked(ANSWER, { source: `${ANSWER} # changed` })])).toBe("started");
  });

  it("is not started before anything was run or written", () => {
    expect(progressOf([instructions, code(ANSWER), answerBox("")])).toBe("not_started");
  });

  it("counts written answers", () => {
    expect(progressOf([answerBox("My answer"), answerBox(" ")])).toBe("started");
    expect(progressOf([answerBox("My answer"), answerBox("And this")])).toBe("done");
  });

  it("without answers or tests, is done once all code ran", () => {
    expect(progressOf([worked("a()"), code("b()")])).toBe("started");
    expect(progressOf([worked("a()"), worked("b()")])).toBe("done");
  });

  it("is null where there is nothing to do", () => {
    expect(progressOf([instructions])).toBeNull();
  });
});
