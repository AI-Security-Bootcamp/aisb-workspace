// What a link in the instructions points at, which decides what a click does.

export type LinkTarget =
  /** Another site: opens in a new browser tab. */
  | { kind: "external" }
  /** A heading on this page. */
  | { kind: "anchor"; id: string }
  /** A text file next to the lab: opens in the file viewer, at `line` if given (counted from 1). */
  | { kind: "file"; path: string; line: number | null; endLine: number | null }
  /** A local file that is not text (an image, a PDF): the browser shows it in a new tab. */
  | { kind: "asset"; path: string };

const HAS_SCHEME = /^[a-z][a-z0-9+.-]*:/i;
const NOT_TEXT = /\.(png|jpe?g|gif|webp|svg|bmp|ico|pdf|zip|gz|mp4|webm|mp3|wav)$/i;
/** GitHub's line anchors: `#L75`, or `#L75-L80` for a range. */
const LINE_ANCHOR = /^L(\d+)(?:-L?(\d+))?$/;

export function classifyLink(href: string): LinkTarget {
  if (href.startsWith("#")) return { kind: "anchor", id: decode(href.slice(1)) };
  if (HAS_SCHEME.test(href) || href.startsWith("//")) return { kind: "external" };

  const [beforeFragment, fragment = ""] = splitOnce(href, "#");
  const path = decode(splitOnce(beforeFragment, "?")[0]);
  if (NOT_TEXT.test(path)) return { kind: "asset", path };
  return { kind: "file", path, ...parseLineAnchor(fragment) };
}

export function parseLineAnchor(fragment: string): { line: number | null; endLine: number | null } {
  const match = LINE_ANCHOR.exec(fragment);
  if (match === null) return { line: null, endLine: null };
  const line = Number(match[1]);
  const endLine = match[2] === undefined ? null : Math.max(line, Number(match[2]));
  return { line, endLine };
}

/** Whether a URL in the instructions is a path relative to the lab's folder (served under `/files/`). */
export function isRelativePath(url: string): boolean {
  return url !== "" && !HAS_SCHEME.test(url) && !url.startsWith("/") && !url.startsWith("#");
}

function splitOnce(text: string, separator: string): [string, string?] {
  const at = text.indexOf(separator);
  return at < 0 ? [text] : [text.slice(0, at), text.slice(at + 1)];
}

function decode(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text; // a stray "%": take the text as written
  }
}
