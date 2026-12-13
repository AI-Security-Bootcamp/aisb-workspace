import { describe, expect, it } from "vitest";
import type { Output } from "../protocol";
import type { OutputItem } from "../store";
import {
  CHECK_MY_UNDERSTANDING,
  HINT_NOT_SOLUTION,
  REVIEW_MY_SOLUTION,
  suggestionsFor,
  WHAT_IS_THIS_TEST_CHECKING,
  WHY_DID_THIS_FAIL,
} from "./suggestions";

type Facts = Parameters<typeof suggestionsFor>[0];

function cell(fields: Partial<Facts> = {}): Facts {
  return {
    cell_type: "code",
    status: "idle",
    source: "answer()",
    executed_source: "answer()",
    run_ok: true,
    options: {},
    outputs: [],
    outputs_are_old: false,
    ...fields,
  };
}

function error(ename: string, ...traceback: string[]): OutputItem[] {
  const output: Output = { output_type: "error", ename, evalue: "", traceback };
  return [{ key: 1, output }];
}

const failed = (fields: Partial<Facts> = {}) => cell({ run_ok: false, outputs: error("ZeroDivisionError"), ...fields });
const exercise = { exercise: "roc_curve" };

describe("after a failed run", () => {
  it("offers to explain the failure", () => {
    expect(suggestionsFor(failed())).toEqual([WHY_DID_THIS_FAIL]);
  });

  it("offers a hint as well when the cell is an exercise", () => {
    expect(suggestionsFor(failed({ options: exercise }))).toEqual([WHY_DID_THIS_FAIL, HINT_NOT_SOLUTION]);
  });

  it.each([
    ["an assertion", error("AssertionError", "AssertionError: Expected 0.5, got None")],
    ["a frame in a test file", error("TypeError", "File ~/lab/section2_test.py:14, in check_monitor(solution)")],
    [
      "a frame in a test function",
      error("TypeError", "File \x1b[32m~/lab/utils.py:31\x1b[0m, in \x1b[36mtest_roc_curve\x1b[0m(solution)"),
    ],
  ])("asks what the test checks when the error came from %s", (_, outputs) => {
    expect(suggestionsFor(failed({ outputs, options: exercise }))).toEqual([
      WHY_DID_THIS_FAIL,
      WHAT_IS_THIS_TEST_CHECKING,
      HINT_NOT_SOLUTION,
    ]);
  });

  it("does not mention a test for an error in the participant's own code", () => {
    const outputs = error("NameError", "Cell In[4], line 2, in attest_scores(values)", "NameError: name 'x'");
    expect(suggestionsFor(failed({ outputs }))).toEqual([WHY_DID_THIS_FAIL]);
  });
});

describe("after a run that passed", () => {
  it("offers a review and a check of understanding on an exercise", () => {
    expect(suggestionsFor(cell({ options: exercise }))).toEqual([REVIEW_MY_SOLUTION, CHECK_MY_UNDERSTANDING]);
  });

  it("offers nothing on an ordinary cell", () => {
    expect(suggestionsFor(cell())).toEqual([]);
  });
});

describe("when the last run says nothing about the code on screen", () => {
  it.each([
    ["not run yet", { executed_source: null, run_ok: null }],
    ["edited since it ran and failed", { run_ok: false, source: "answer(2)" }],
    ["edited since it ran and passed", { source: "answer(2)" }],
    ["running", { status: "running", run_ok: null }],
    ["queued", { status: "queued" }],
  ] as const)("offers nothing for an exercise that is %s", (_, fields) => {
    expect(suggestionsFor(cell({ options: exercise, ...fields }))).toEqual([]);
  });
});

describe("when the output is from an earlier session of Workspace", () => {
  // The cell has not run in this kernel, but what it showed last time is still under it.
  const restored = (fields: Partial<Facts> = {}) =>
    cell({ executed_source: null, run_ok: null, outputs_are_old: true, ...fields });

  it("still offers to explain an error that is on screen", () => {
    expect(suggestionsFor(restored({ outputs: error("ZeroDivisionError") }))).toEqual([WHY_DID_THIS_FAIL]);
    expect(suggestionsFor(restored({ outputs: error("AssertionError"), options: exercise }))).toEqual([
      WHY_DID_THIS_FAIL,
      WHAT_IS_THIS_TEST_CHECKING,
      HINT_NOT_SOLUTION,
    ]);
  });

  it("offers nothing for old output without an error: whether it passed is not known", () => {
    expect(suggestionsFor(restored({ options: exercise }))).toEqual([]);
  });

  it("stops once the cell runs again", () => {
    const rerunning = restored({ outputs: error("ZeroDivisionError"), status: "running" });
    expect(suggestionsFor(rerunning)).toEqual([]);
  });
});

describe("questions written by the lab's author", () => {
  const prompts = ["What else could a monitor look at?", "How would an attacker evade this?"];

  it("are always offered on their cell", () => {
    expect(suggestionsFor(cell({ options: { prompts }, executed_source: null, run_ok: null }))).toEqual(prompts);
  });

  it("come after the ones that fit the last run", () => {
    expect(suggestionsFor(failed({ options: { prompts } }))).toEqual([WHY_DID_THIS_FAIL, ...prompts]);
  });

  it("are not repeated, and anything that is not text is left out", () => {
    // A lab file can hold anything here, whatever the type says.
    const prompts = [REVIEW_MY_SOLUTION, "", 7, "One more?"] as string[];
    const options = { ...exercise, prompts };
    expect(suggestionsFor(cell({ options }))).toEqual([REVIEW_MY_SOLUTION, CHECK_MY_UNDERSTANDING, "One more?"]);
  });
});

it("offers nothing on a text cell", () => {
  expect(suggestionsFor(cell({ cell_type: "markdown", options: { prompts: ["Why?"] } }))).toEqual([]);
});
