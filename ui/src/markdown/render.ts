// Markdown to safe HTML, for instructions, notes, form descriptions and the
// assistant's messages.
//
// GitHub-flavoured Markdown (marked), with Python code blocks highlighted
// and given a copy button, headings given ids (for the outline and `#anchor` links), LaTeX kept intact
// for MathJax, and the result sanitised (DOMPurify). Paths relative to the lab's
// folder are pointed at the server's `/files/` route.

import { replaceMath } from "@jupyterlab/rendermime/lib/latex";
import DOMPurify from "dompurify";
import { Marked, type MarkedExtension } from "marked";
import { CELL_MENTION_AT_START, nextMentionIndex } from "../assistant/mentions";
import { serverUrl } from "../connection";
import { escapeHtml, highlightPython } from "../editor/highlight";
import { classifyLink, isRelativePath } from "./links";
import { type HeadingToken, parseMarkdown, ratingsOf } from "./parse";

const renderer: MarkedExtension["renderer"] = {
  code({ text, lang }) {
    const language = (lang ?? "").trim().split(/\s+/)[0];
    const body = language === "python" || language === "py" ? highlightPython(text) : escapeHtml(text);
    return `<pre class="code-block"><code>${body}</code></pre>\n`;
  },
  blockquote({ text }) {
    // An exercise's difficulty and importance: side by side as badges, not run together as one sentence.
    const ratings = ratingsOf(text);
    if (ratings === null) return false; // any other quote is drawn as usual
    const badges = ratings.map(
      ({ label, value, outOf }) =>
        `<span class="rating">${escapeHtml(label)} <span class="rating-value"><b>${value}</b>/${outOf}</span></span>`,
    );
    return `<p class="ratings">${badges.join("")}</p>\n`;
  },
  heading(token: HeadingToken) {
    const id = token.id ? ` id="${escapeHtml(token.id)}"` : "";
    return `<h${token.depth}${id}>${this.parser.parseInline(token.tokens)}</h${token.depth}>\n`;
  },
};

/**
 * In the lab's own text a code block is often a command for a terminal, so it
 * gets a button that copies it (the Markdown component makes the button work).
 */
const labRenderer: MarkedExtension["renderer"] = {
  ...renderer,
  code(token) {
    const block = renderer.code!.call(this, token) as string;
    const button = `<button type="button" class="copy-code" title="Copy to the clipboard" aria-label="Copy this code"></button>`;
    return `<div class="code-block-frame">${button}${block}</div>\n`;
  },
};

const labMarkdown = new Marked({ gfm: true, renderer: labRenderer });

/** Markdown that a cell displays as output: drawn by Jupyter's renderer, which has no use for the button. */
const outputMarkdown = new Marked({ gfm: true, renderer });

/** A cell as the chat shows it: a chip that leads to the cell (see the Markdown component). */
const cellChip = (id: string) => `<button type="button" class="cell-ref" data-cell="${id}">${id}</button>`;

/** The assistant's Markdown: as the lab's, plus `cell:c07` (with or without backticks) drawn as a chip. */
const chatMarkdown = new Marked({
  gfm: true,
  renderer: {
    ...labRenderer,
    codespan({ text }) {
      const mention = CELL_MENTION_AT_START.exec(text);
      return mention && mention[0] === text ? cellChip(mention[1]) : false;
    },
  },
  extensions: [
    {
      name: "cellMention",
      level: "inline",
      start: nextMentionIndex,
      tokenizer(source) {
        const mention = CELL_MENTION_AT_START.exec(source);
        return mention ? { type: "cellMention", raw: mention[0], id: mention[1] } : undefined;
      },
      renderer: (token) => cellChip(token.id as string),
    },
  ],
});

export interface RenderedMarkdown {
  html: string;
  /** The HTML holds LaTeX (`$...$`) that still has to be typeset. */
  hasMath: boolean;
}

export interface MarkdownOptions {
  /** Draw mentions of cells (`cell:c07`) as chips: for the assistant's messages. */
  cellMentions?: boolean;
}

export function renderMarkdown(source: string, options: MarkdownOptions = {}): RenderedMarkdown {
  const dialect = options.cellMentions ? chatMarkdown : labMarkdown;
  const { tokens, math } = parseMarkdown(source, dialect);
  const html = replaceMath(dialect.parser(tokens), math);
  return { html: sanitizer.sanitize(html, { ADD_ATTR: ["target"] }), hasMath: math.length > 0 };
}

/**
 * Markdown as HTML that has NOT been sanitised: only for a caller that
 * sanitises the result itself (Jupyter's Markdown output renderer does).
 */
export function markdownToUnsafeHtml(source: string): string {
  return outputMarkdown.parse(source, { async: false });
}

// A sanitiser of our own, so its hooks apply to this module's output only.
const sanitizer = DOMPurify(window);

sanitizer.addHook("afterSanitizeAttributes", (node) => {
  if (node instanceof HTMLImageElement) {
    const source = node.getAttribute("src") ?? "";
    if (isRelativePath(source)) node.setAttribute("src", fileUrl(source));
    return;
  }
  if (!(node instanceof HTMLAnchorElement) || !node.hasAttribute("href")) return;

  const href = node.getAttribute("href")!;
  const target = classifyLink(href);
  if (target.kind === "anchor") return;
  if (target.kind === "file") {
    // The Markdown component opens these in the file viewer. The href stays as
    // a fallback for "open in new tab".
    node.dataset.filePath = target.path;
    if (target.line !== null) node.dataset.fileLine = String(target.line);
    if (target.endLine !== null) node.dataset.fileEndLine = String(target.endLine);
  }
  if (target.kind !== "external" && isRelativePath(href)) node.setAttribute("href", fileUrl(href));
  node.setAttribute("target", "_blank");
  node.setAttribute("rel", "noopener noreferrer");
});

/** Where the server serves a file from the lab's folder. */
function fileUrl(relativePath: string): string {
  return serverUrl(`files/${relativePath}`).href;
}
