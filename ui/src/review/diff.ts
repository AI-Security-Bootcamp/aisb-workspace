// The difference between a cell before and after the assistant's edit: whole
// lines removed and added, and within a rewritten line the words that changed.

import { diffWordsWithSpace, structuredPatch } from "diff";

export interface DiffSegment {
  text: string;
  /** The part of a rewritten line that differs from its counterpart. */
  changed: boolean;
}

export interface DiffLine {
  kind: "context" | "added" | "removed";
  segments: DiffSegment[];
}

/** A run of changed lines with a little unchanged text around it. */
export type DiffHunk = DiffLine[];

/** Lines less alike than this are shown as replaced outright: marking "what changed" would be noise. */
const ALIKE_ENOUGH = 0.5;

export function diffLines(before: string, after: string, context = 2): DiffHunk[] {
  const patch = structuredPatch("", "", asLines(before), asLines(after), "", "", { context });
  return patch.hunks.map((hunk) => withChangedWords(hunk.lines.filter((line) => !line.startsWith("\\"))));
}

/**
 * A text as whole lines. The final newline keeps "no newline at end of file"
 * out of the picture; an empty text has no lines at all, so writing into an
 * empty cell shows as additions only, not as an empty line replaced.
 */
function asLines(text: string): string {
  return text === "" ? "" : `${text}\n`;
}

/** Turn a hunk's `+`/`-`/space-prefixed lines into DiffLines, pairing rewritten lines to mark their changed words. */
function withChangedWords(lines: string[]): DiffHunk {
  const hunk: DiffHunk = [];
  let index = 0;
  while (index < lines.length) {
    if (!lines[index].startsWith("-")) {
      const kind = lines[index].startsWith("+") ? "added" : "context";
      hunk.push(wholeLine(kind, lines[index].slice(1)));
      index++;
      continue;
    }
    // A block of removed lines directly followed by added lines is a rewrite: pair them in order.
    const removed = takeWhile(lines, index, "-");
    const added = takeWhile(lines, index + removed.length, "+");
    const pairs = removed.map((line, position) =>
      position < added.length ? changedWords(line, added[position]) : null,
    );
    removed.forEach((line, position) => hunk.push(pairs[position]?.removed ?? wholeLine("removed", line)));
    added.forEach((line, position) => hunk.push(pairs[position]?.added ?? wholeLine("added", line)));
    index += removed.length + added.length;
  }
  return hunk;
}

function takeWhile(lines: string[], start: number, prefix: string): string[] {
  let end = start;
  while (end < lines.length && lines[end].startsWith(prefix)) end++;
  return lines.slice(start, end).map((line) => line.slice(1));
}

function wholeLine(kind: DiffLine["kind"], text: string): DiffLine {
  return { kind, segments: [{ text, changed: false }] };
}

/** The same line before and after, with the differing words marked; null if the two have little in common. */
function changedWords(before: string, after: string): { removed: DiffLine; added: DiffLine } | null {
  const parts = diffWordsWithSpace(before, after);
  const shared = parts
    .filter((part) => !part.added && !part.removed)
    .reduce((sum, part) => sum + part.value.trim().length, 0);
  const longest = Math.max(before.trim().length, after.trim().length);
  if (longest === 0 || shared / longest < ALIKE_ENOUGH) return null;
  return {
    removed: {
      kind: "removed",
      segments: parts.filter((part) => !part.added).map((part) => ({ text: part.value, changed: part.removed })),
    },
    added: {
      kind: "added",
      segments: parts.filter((part) => !part.removed).map((part) => ({ text: part.value, changed: part.added })),
    },
  };
}
