// Positions in a cell's code, as the editor and as the kernel count them.
//
// The editor (like all JavaScript) counts UTF-16 units, in which most emoji
// take two; Python counts characters. A cursor position has to be converted
// on its way to the kernel and back, or everything after an emoji is off by one.

const SURROGATE = /[\ud800-\udfff]/;

/** A position in `text` counted in UTF-16 units, as the number of characters before it. */
export function toCharacterOffset(text: string, unitOffset: number): number {
  const before = text.slice(0, unitOffset);
  // The common case: nothing outside the Basic Multilingual Plane, so both counts agree.
  if (!SURROGATE.test(before)) return unitOffset;
  return [...before].length;
}

/** The reverse: a position counted in characters, as UTF-16 units. */
export function toUnitOffset(text: string, characterOffset: number): number {
  if (!SURROGATE.test(text)) return characterOffset;
  let units = 0;
  let characters = 0;
  for (const character of text) {
    if (characters === characterOffset) break;
    units += character.length;
    characters += 1;
  }
  // A position past the end is as far past it in units as in characters.
  return units + (characterOffset - characters);
}
