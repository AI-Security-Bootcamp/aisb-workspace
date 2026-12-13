import { describe, expect, it } from "vitest";
import { runStateOf } from "./runState";

const ran = { status: "idle", source: "x = 1", executed_source: "x = 1", run_ok: true } as const;

describe("runStateOf", () => {
  it("is not_run until the cell has run in this kernel", () => {
    expect(runStateOf({ ...ran, executed_source: null, run_ok: null })).toBe("not_run");
  });

  it("reports queued and running whatever happened before", () => {
    expect(runStateOf({ ...ran, status: "queued" })).toBe("queued");
    expect(runStateOf({ ...ran, status: "running", run_ok: null })).toBe("running");
  });

  it("tells a clean run from one that raised", () => {
    expect(runStateOf(ran)).toBe("ok");
    expect(runStateOf({ ...ran, run_ok: false })).toBe("error");
  });

  it("does not take a run with no reported outcome for a success", () => {
    expect(runStateOf({ ...ran, run_ok: null })).toBe("error");
  });

  it("is edited once the source differs from what ran, even if that run failed", () => {
    expect(runStateOf({ ...ran, source: "x = 2" })).toBe("edited");
    expect(runStateOf({ ...ran, source: "x = 2", run_ok: false })).toBe("edited");
  });
});
