// @vitest-environment jsdom

import { afterEach, describe, expect, it, vi } from "vitest";

/** The module as it loads on this platform. */
async function keysOn(platform: string) {
  vi.resetModules();
  vi.stubGlobal("navigator", { platform });
  return import("./keys");
}

const press = (init: KeyboardEventInit) => new KeyboardEvent("keydown", init);

describe("the assistant's shortcut", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("is Ctrl+Alt+B", async () => {
    const { ASSISTANT_SHORTCUT, isAssistantShortcut } = await keysOn("Win32");
    expect(ASSISTANT_SHORTCUT).toBe("Ctrl+Alt+B");
    expect(isAssistantShortcut(press({ key: "b", code: "KeyB", ctrlKey: true, altKey: true }))).toBe(true);
    expect(isAssistantShortcut(press({ key: "b", code: "KeyB", ctrlKey: true }))).toBe(false);
    expect(isAssistantShortcut(press({ key: "n", code: "KeyB", ctrlKey: true, altKey: true }))).toBe(false);
  });

  it("is Cmd+Option+B on a Mac, where Option changes the character", async () => {
    const { ASSISTANT_SHORTCUT, isAssistantShortcut } = await keysOn("MacIntel");
    expect(ASSISTANT_SHORTCUT).toBe("Cmd+Option+B");
    expect(isAssistantShortcut(press({ key: "∫", code: "KeyB", metaKey: true, altKey: true }))).toBe(true);
    expect(isAssistantShortcut(press({ key: "∫", code: "KeyB", altKey: true }))).toBe(false);
  });
});
