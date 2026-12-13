import { describe, expect, it } from "vitest";
import { toCharacterOffset, toUnitOffset } from "./offsets";

const PLAIN = "import os\nos.pa";
// "🙂" is one character and two UTF-16 units; "é" and "→" are one of each.
const EMOJI = 'label = "🙂 → é"\nos.pa';

describe("toCharacterOffset", () => {
  it("leaves positions alone in text the two counts agree on", () => {
    expect(toCharacterOffset(PLAIN, PLAIN.length)).toBe(PLAIN.length);
    expect(toCharacterOffset(EMOJI, 5)).toBe(5);
  });

  it("counts an emoji before the position once", () => {
    expect(toCharacterOffset(EMOJI, EMOJI.length)).toBe(EMOJI.length - 1);
    expect(toCharacterOffset("🙂🙂x", 4)).toBe(2);
  });

  it("handles a position in the middle of an emoji, and the start of the text", () => {
    expect(toCharacterOffset("🙂x", 1)).toBe(1);
    expect(toCharacterOffset("🙂x", 0)).toBe(0);
  });
});

describe("toUnitOffset", () => {
  it("leaves positions alone in text the two counts agree on", () => {
    expect(toUnitOffset(PLAIN, 12)).toBe(12);
  });

  it("counts an emoji before the position twice", () => {
    expect(toUnitOffset("🙂🙂x", 2)).toBe(4);
    expect(toUnitOffset(EMOJI, 3)).toBe(3);
  });

  it("undoes toCharacterOffset at every character boundary", () => {
    for (let unit = 0; unit <= EMOJI.length; unit++) {
      const insideEmoji = unit === EMOJI.indexOf("🙂") + 1;
      if (!insideEmoji) expect(toUnitOffset(EMOJI, toCharacterOffset(EMOJI, unit))).toBe(unit);
    }
  });

  it("keeps a position past the end past the end", () => {
    expect(toUnitOffset("🙂", 3)).toBe(4);
  });
});
