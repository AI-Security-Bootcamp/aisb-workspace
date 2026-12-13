// Markdown to safe HTML, for instructions, notes and form descriptions.
//
// GitHub-flavoured Markdown (marked), with Python code blocks highlighted,
// headings given ids (for the outline and `#anchor` links), LaTeX kept intact
// for MathJax, and the result sanitised (DOMPurify). Paths relative to the lab's
// folder are pointed at the server's `/files/` route.

import { replaceMath } from "@jupyterlab/rendermime/lib/latex";
import DOMPurify from "dompurify";
import { Marked } from "marked";
import { serverUrl } from "../connection";
import { escapeHtml, highlightPython } from "../editor/highlight";
import { classifyLink, isRelativePath } from "./links";
import { type HeadingToken, parseMarkdown } from "./parse";

const marked = new Marked({
  gfm: true,
  renderer: {
    code({ text, lang }) {
      const language = (lang ?? "").trim().split(/\s+/)[0];
      const body = language === "python" || language === "py" ? highlightPython(text) : escapeHtml(text);
      return `<pre class="code-block"><code>${body}</code></pre>\n`;
    },
    heading(token: HeadingToken) {
      const id = token.id ? ` id="${escapeHtml(token.id)}"` : "";
      return `<h${token.depth}${id}>${this.parser.parseInline(token.tokens)}</h${token.depth}>\n`;
    },
  },
});

export interface RenderedMarkdown {
  html: string;
  /** The HTML holds LaTeX (`$...$`) that still has to be typeset. */
  hasMath: boolean;
}

export function renderMarkdown(source: string): RenderedMarkdown {
  const { tokens, math } = parseMarkdown(source);
  const html = replaceMath(marked.parser(tokens), math);
  return { html: sanitizer.sanitize(html, { ADD_ATTR: ["target"] }), hasMath: math.length > 0 };
}

/**
 * Markdown as HTML that has NOT been sanitised: only for a caller that
 * sanitises the result itself (Jupyter's Markdown output renderer does).
 */
export function markdownToUnsafeHtml(source: string): string {
  return marked.parse(source, { async: false });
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
