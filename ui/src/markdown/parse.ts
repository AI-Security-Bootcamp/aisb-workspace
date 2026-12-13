// The first half of Markdown rendering, which needs no browser: split a source
// into tokens, set LaTeX aside, and give the headings their ids.

import { removeMath } from "@jupyterlab/rendermime/lib/latex";
import { Marked, type Token, type Tokens } from "marked";

export interface Heading {
  level: number;
  /** The heading as plain text. */
  text: string;
  /** The `id` of the rendered heading element; unique within one Markdown source. */
  id: string;
}

/** A heading token once `parseMarkdown` has given it its id. */
export interface HeadingToken extends Tokens.Heading {
  id?: string;
}

export interface ParsedMarkdown {
  tokens: Token[];
  /** LaTeX taken out of the source; `@@0@@`, `@@1@@`… stand in for it in the tokens. */
  math: string[];
  headings: Heading[];
}

const plainMarkdown = new Marked({ gfm: true });

/** `dialect` is the Markdown parser to split with, for callers whose Markdown has extensions. */
export function parseMarkdown(source: string, dialect: Marked = plainMarkdown): ParsedMarkdown {
  // Markdown would mangle LaTeX (`_` reads as emphasis), so math is taken out
  // before parsing and put back once the HTML exists.
  const mayHaveMath = /\$|\\\(|\\\[|\\begin\{/.test(source);
  const { text, math } = mayHaveMath ? removeMath(source) : { text: source, math: [] };
  const tokens = dialect.lexer(text);
  return { tokens, math, headings: assignHeadingIds(tokens, math) };
}

/** The headings (h1 to h3) of a Markdown source, for the outline. */
export function outlineOf(source: string): Heading[] {
  return parseMarkdown(source).headings.filter((heading) => heading.level <= 3);
}

/** Give each top-level heading an id made from its text, as GitHub does. */
function assignHeadingIds(tokens: Token[], math: string[]): Heading[] {
  const used = new Map<string, number>();
  const headings: Heading[] = [];
  for (const token of tokens) {
    if (token.type !== "heading") continue;
    const heading = token as HeadingToken;
    const text = plainText(heading.text);
    const slug = slugify(text) || "section";
    const repeats = used.get(slug) ?? 0;
    used.set(slug, repeats + 1);
    heading.id = repeats === 0 ? slug : `${slug}-${repeats}`;
    const shown = text.replace(/@@(\d+)@@/g, (placeholder, index) => math[Number(index)] ?? placeholder);
    headings.push({ level: heading.depth, text: shown, id: heading.id });
  }
  return headings;
}

/** Inline Markdown without its markup: `**Run** the [tests](t.py)` becomes `Run the tests`. */
function plainText(inlineMarkdown: string): string {
  return inlineMarkdown
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/<[^>]+>/g, "")
    .replace(/[`*]/g, "")
    .trim();
}

function slugify(text: string): string {
  return text
    .toLowerCase()
    .replace(/[^\p{L}\p{N}\s_-]/gu, "")
    .trim()
    .replace(/\s+/g, "-");
}

// ---- an exercise's ratings ----

/** One line of an exercise's ratings: `**Difficulty**: 2/5`. */
export interface Rating {
  label: string;
  value: number;
  outOf: number;
}

const RATING_LINE = /^\*\*([\p{L} ]+)\*\*:\s*(\d+)\s*\/\s*(\d+)$/u;

/**
 * The ratings a blockquote holds, if ratings are all it holds: the labs put
 *
 *     > **Difficulty**: 2/5
 *     > **Importance**: 4/5
 *
 * under each exercise's heading. Markdown joins such lines into one paragraph,
 * so they are recognised here and drawn as separate badges instead. `text` is
 * the blockquote's content without its `>` markers; null if it is anything else.
 */
export function ratingsOf(text: string): Rating[] | null {
  const lines = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line !== "");
  const ratings: Rating[] = [];
  for (const line of lines) {
    const match = RATING_LINE.exec(line);
    if (match === null) return null;
    ratings.push({ label: match[1].trim(), value: Number(match[2]), outOf: Number(match[3]) });
  }
  return ratings.length > 0 ? ratings : null;
}
