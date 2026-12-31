// Markdown to safe HTML, for instructions, notes, form descriptions and the
// assistant's messages.
//
// GitHub-flavoured Markdown (marked), with Python code blocks highlighted
// and given a copy button, headings given ids (for the outline and `#anchor`
// links), LaTeX kept intact for MathJax, and the result sanitised (DOMPurify).
// Paths relative to the lab's folder are pointed at the server's `/files/` route.
//
// Two levels of trust. The lab's own text may use HTML (hints in `<details>`,
// sized images). Text the assistant wrote may not: it can repeat whatever a
// web page or a file told it to, so its HTML is shown as text and it cannot
// make the page fetch anything from another site (which would be a way to
// send data out).

import { replaceMath } from "@jupyterlab/rendermime/lib/latex";
import DOMPurify, { type Config } from "dompurify";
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

/** Code blocks in these languages are commands for a terminal. */
const SHELL = /^(bash|sh|shell|zsh|console)$/i;

/**
 * Whether a code block gets Run and Paste: a shell block, unless its fence says `no-run`
 * (```bash no-run): a command for another machine (the participant's laptop), or one shown
 * only to be read, such as an attack payload.
 */
export function isRunnable(info: string | undefined): boolean {
  const [language = "", ...flags] = (info ?? "").trim().split(/\s+/);
  return SHELL.test(language) && !flags.includes("no-run");
}

/**
 * Control characters other than tab and newline. A page does not show them, but a terminal
 * acts on them: an escape sequence in a command could run lines that were only pasted.
 */
// eslint-disable-next-line no-control-regex -- matching control characters is the point
const CONTROL_CHARACTERS = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f]/g;

/**
 * A code block gets a button that copies it; a shell block also gets buttons
 * that run it in the terminal, or put it there to edit first (the Markdown
 * component makes the buttons work).
 */
const labRenderer: MarkedExtension["renderer"] = {
  ...renderer,
  code(token) {
    // What is shown is what is copied, pasted and run: without characters nobody can see.
    const shown = { ...token, text: token.text.replace(CONTROL_CHARACTERS, "") };
    const block = renderer.code!.call(this, shown) as string;
    const copy = `<button type="button" class="copy-code" title="Copy to the clipboard" aria-label="Copy this code"></button>`;
    const terminal = isRunnable(token.lang)
      ? `<button type="button" class="run-code" title="Run this in the terminal" aria-label="Run this in the terminal"></button>` +
        `<button type="button" class="paste-code" title="Put this in the terminal without running it, to edit it first" aria-label="Paste this into the terminal"></button>`
      : "";
    return `<div class="code-block-frame"><div class="code-actions">${terminal}${copy}</div>${block}</div>\n`;
  },
};

/** What the assistant wrote: Markdown only. */
const untrustedRenderer: MarkedExtension["renderer"] = {
  ...labRenderer,
  // HTML is shown as the text it is, not acted on.
  html({ text, block }) {
    return block ? `<p>${escapeHtml(text)}</p>\n` : escapeHtml(text);
  },
  // A picture from another site would be fetched the moment the message is drawn; show a link to it instead.
  image({ href, text }) {
    if (isRelativePath(href)) return false; // a file next to the lab: drawn as usual
    return `<a href="${escapeHtml(href)}">${escapeHtml(text || href)}</a>`;
  },
  // No ids: they would share the page with the application's own.
  heading(token) {
    return `<h${token.depth}>${this.parser.parseInline(token.tokens)}</h${token.depth}>\n`;
  },
};

/** A cell as the chat shows it: a chip that leads to the cell (see the Markdown component). */
const cellChip = (id: string) => `<button type="button" class="cell-ref" data-cell="${id}">${id}</button>`;

/** The lab's own Markdown: instructions and the participant's notes. */
const labMarkdown = new Marked({ gfm: true, renderer: labRenderer });

/** A cell the assistant wrote, until the participant has kept it. */
const untrustedMarkdown = new Marked({ gfm: true, renderer: untrustedRenderer });

/** The assistant's messages: as above, plus `cell:c07` (with or without backticks) drawn as a chip. */
const chatMarkdown = new Marked({
  gfm: true,
  renderer: {
    ...untrustedRenderer,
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

/**
 * Markdown that a cell displays as output (`display(Markdown(...))`): drawn by
 * Jupyter's renderer, which has no use for the copy button.
 */
const outputMarkdown = new Marked({ gfm: true, renderer });

export interface RenderedMarkdown {
  html: string;
  /** The HTML holds LaTeX (`$...$`) that still has to be typeset. */
  hasMath: boolean;
}

export interface MarkdownOptions {
  /**
   * The assistant wrote this (a cell it added or edited that has not been kept
   * yet): Markdown only, and nothing is loaded from other sites.
   */
  untrusted?: boolean;
  /** One of the assistant's messages: untrusted, and mentions of cells (`cell:c07`) are drawn as chips. */
  cellMentions?: boolean;
}

export function renderMarkdown(source: string, options: MarkdownOptions = {}): RenderedMarkdown {
  const untrusted = options.untrusted || options.cellMentions;
  const dialect = options.cellMentions ? chatMarkdown : untrusted ? untrustedMarkdown : labMarkdown;
  const { tokens, math } = parseMarkdown(source, dialect);
  const html = replaceMath(dialect.parser(tokens), math.map(escapeQuotes));
  const sanitizer = untrusted ? untrustedSanitizer : labSanitizer;
  return { html: sanitizer.sanitize(html, SANITIZE), hasMath: math.length > 0 };
}

/**
 * Markdown as HTML that has NOT been sanitised, for Jupyter's Markdown output
 * renderer. Nothing sanitises it afterwards either: outputs are drawn as
 * trusted (see outputs/jupyter.ts), because they come from code that ran in
 * the participant's own kernel, which can already do more than a page can.
 */
export function markdownToUnsafeHtml(source: string): string {
  return outputMarkdown.parse(source, { async: false });
}

/**
 * Math as it goes back into the HTML. `removeMath` escaped `&`, `<` and `>`, but not quotes,
 * and math can land inside an attribute (an image's alt text, a link's title), where a quote
 * would end the attribute and let the rest add attributes of its own. In text the entities
 * read as the same characters, so MathJax sees the math unchanged.
 */
function escapeQuotes(math: string): string {
  return math.replaceAll('"', "&quot;").replaceAll("'", "&#39;");
}

// ---- sanitising ----

/**
 * HTML elements only (no SVG or MathML: LaTeX is typeset after sanitising),
 * and none that could restyle the page or imitate its controls. Buttons are
 * dealt with in `keepOwnButtons`; `target` on links is set by `tightenLinks`.
 */
const SANITIZE: Config = {
  USE_PROFILES: { html: true },
  FORBID_TAGS: ["style", "form", "input", "textarea", "select"],
  FORBID_ATTR: ["style"],
};

/** The buttons this module itself writes; any other button is removed. */
const OWN_BUTTONS = ["copy-code", "run-code", "paste-code", "cell-ref"];

/** The classes this module itself writes: the only ones untrusted text may carry. */
const OWN_CLASS =
  /^(code-block|code-block-frame|code-actions|copy-code|run-code|paste-code|cell-ref|ratings|rating|rating-value|tok-[\w-]+)$/;

// Sanitisers of our own, so their hooks apply to this module's output only.
const labSanitizer = newSanitizer();
const untrustedSanitizer = newSanitizer(keepFetchesLocal);

// Whatever gets past the renderer, untrusted text cannot pose as part of the application.
untrustedSanitizer.addHook("afterSanitizeAttributes", (node) => {
  node.removeAttribute("id");
  const classes = (node.getAttribute("class") ?? "").split(/\s+/).filter((name) => OWN_CLASS.test(name));
  if (classes.length > 0) node.setAttribute("class", classes.join(" "));
  else node.removeAttribute("class");
});

/** `first` runs on each element's attributes before links are pointed at the lab's files. */
function newSanitizer(first?: (node: Element) => void) {
  const sanitizer = DOMPurify(window);
  sanitizer.addHook("uponSanitizeElement", keepOwnButtons);
  if (first) sanitizer.addHook("afterSanitizeAttributes", first);
  sanitizer.addHook("afterSanitizeAttributes", tightenLinks);
  return sanitizer;
}

/**
 * Untrusted text loads nothing from another site, whatever the renderer let through: no
 * `src` but a file next to the lab, and none of the other attributes that fetch.
 */
function keepFetchesLocal(node: Element): void {
  for (const name of ["srcset", "poster", "background"]) node.removeAttribute(name);
  const source = node.getAttribute("src");
  if (source !== null && !isRelativePath(source)) node.removeAttribute("src");
}

function keepOwnButtons(node: Node): void {
  if (node.nodeName !== "BUTTON") return;
  const button = node as Element;
  if (!OWN_BUTTONS.some((name) => button.classList.contains(name))) button.remove();
}

/** Point relative paths at the lab's files, and make every other link open safely in a new tab. */
function tightenLinks(node: Element): void {
  if (node.nodeName === "IMG") {
    const source = node.getAttribute("src") ?? "";
    if (isRelativePath(source)) node.setAttribute("src", fileUrl(source));
    return;
  }
  if ((node.nodeName !== "A" && node.nodeName !== "AREA") || !node.hasAttribute("href")) return;

  const href = node.getAttribute("href")!;
  const target = classifyLink(href);
  if (target.kind === "anchor") return;
  if (target.kind === "file" && node.nodeName === "A") {
    // The Markdown component opens these in the file viewer. The href stays as
    // a fallback for "open in new tab".
    const link = node as HTMLElement;
    link.dataset.filePath = target.path;
    if (target.line !== null) link.dataset.fileLine = String(target.line);
    if (target.endLine !== null) link.dataset.fileEndLine = String(target.endLine);
  }
  if (target.kind !== "external" && isRelativePath(href)) node.setAttribute("href", fileUrl(href));
  node.setAttribute("target", "_blank");
  node.setAttribute("rel", "noopener noreferrer");
}

/** Where the server serves a file from the lab's folder. */
function fileUrl(relativePath: string): string {
  return serverUrl(`files/${relativePath}`).href;
}
