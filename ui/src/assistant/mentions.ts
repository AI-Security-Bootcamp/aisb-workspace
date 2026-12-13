// How cells are referred to in the chat: the assistant writes `cell:c07`, and
// the interface shows that as a chip that leads to the cell.

/** A cell mention at the start of a string; group 1 is the cell's id. */
export const CELL_MENTION_AT_START = /^cell:(c\d+)\b/;

const CELL_MENTION = /\bcell:(c\d+)\b/g;

export type TextPart = string | { cell: string };

/** Split plain text into its ordinary stretches and the cells it mentions. */
export function splitMentions(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let end = 0;
  for (const match of text.matchAll(CELL_MENTION)) {
    if (match.index > end) parts.push(text.slice(end, match.index));
    parts.push({ cell: match[1] });
    end = match.index + match[0].length;
  }
  if (end < text.length) parts.push(text.slice(end));
  return parts;
}

/** Where the next possible cell mention starts in `text`, for the Markdown parser; undefined if none. */
export function nextMentionIndex(text: string): number | undefined {
  const index = text.search(/\bcell:c\d/);
  return index < 0 ? undefined : index;
}
