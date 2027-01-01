import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { FileContent, FileUnchanged } from "../protocol";
import { followFile, type LoadedFile, REREAD_MS } from "./useFile";

describe("followFile", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("sends the shown copy's stamp, keeps it while unchanged, and shows a change", async () => {
    const replies: (FileContent | FileUnchanged | Error)[] = [
      { name: "notes.txt", text: "TODO", stamp: "1-4" },
      { unchanged: true },
      { name: "notes.txt", text: "Done.", stamp: "2-5" },
    ];
    const asked: (string | undefined)[] = [];
    const read = (_path: string, ifChanged?: string) => {
      asked.push(ifChanged);
      const reply = replies.shift()!;
      return reply instanceof Error ? Promise.reject(reply) : Promise.resolve(reply);
    };
    const shown: LoadedFile[] = [];

    const stop = followFile(
      read,
      "notes.txt",
      (file) => shown.push(file),
      () => true,
    );
    await vi.advanceTimersByTimeAsync(2 * REREAD_MS);
    stop();

    expect(asked).toEqual([undefined, "1-4", "1-4"]);
    expect(shown.map((file) => (file.status === "ready" ? file.content.text : file.status))).toEqual(["TODO", "Done."]);
  });

  it("reads in full again after an error, and not at all while the page is hidden", async () => {
    const replies: (FileContent | Error)[] = [
      { name: "notes.txt", text: "v1", stamp: "1-2" },
      new Error("notes.txt does not exist."),
      { name: "notes.txt", text: "v2", stamp: "3-2" },
    ];
    const asked: (string | undefined)[] = [];
    const read = (_path: string, ifChanged?: string) => {
      asked.push(ifChanged);
      const reply = replies.shift()!;
      return reply instanceof Error ? Promise.reject(reply) : Promise.resolve(reply);
    };
    let visible = true;
    const shown: string[] = [];

    const stop = followFile(
      read,
      "notes.txt",
      (file) => shown.push(file.status),
      () => visible,
    );
    await vi.advanceTimersByTimeAsync(2 * REREAD_MS);
    visible = false;
    await vi.advanceTimersByTimeAsync(5 * REREAD_MS);
    stop();

    expect(asked).toEqual([undefined, "1-2", undefined]);
    expect(shown).toEqual(["ready", "error", "ready"]);
  });
});
