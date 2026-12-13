import { memo, type MouseEvent, useEffect, useMemo, useRef } from "react";
import { useOpenFile, useRevealCell, useRunInTerminal } from "../context";
import { typesetMath } from "../math";
import { renderMarkdown } from "./render";

interface MarkdownProps {
  source: string;
  className?: string;
  /** The assistant wrote this and the participant has not kept it yet: its HTML is shown as text. */
  untrusted?: boolean;
  /** One of the assistant's messages: untrusted, with mentions of cells (`cell:c07`) as chips that lead to the cell. */
  cellMentions?: boolean;
  /** Set to false while the text is still being written, so half an equation is not typeset. */
  typeset?: boolean;
}

/** How long a copy button says "Copied". */
const COPIED_MS = 1600;

/**
 * Rendered Markdown. Links to files next to the lab open in the file viewer,
 * and each code block has a button that copies it.
 */
export const Markdown = memo(function Markdown(props: MarkdownProps) {
  const { source, className = "", untrusted = false, cellMentions = false, typeset = true } = props;
  const openFile = useOpenFile();
  const revealCell = useRevealCell();
  const runInTerminal = useRunInTerminal();
  const element = useRef<HTMLDivElement>(null);
  const { html, hasMath } = useMemo(
    () => renderMarkdown(source, { untrusted, cellMentions }),
    [source, untrusted, cellMentions],
  );

  useEffect(() => {
    if (hasMath && typeset && element.current) void typesetMath(element.current);
  }, [html, hasMath, typeset]);

  const onClick = (event: MouseEvent) => {
    const target = event.target as Element;
    const cell = target.closest<HTMLElement>(".cell-ref[data-cell]");
    if (cell !== null) {
      revealCell(cell.dataset.cell!);
      return;
    }
    const copy = target.closest<HTMLElement>(".copy-code");
    if (copy !== null) {
      void copyCodeBlock(copy);
      return;
    }
    const run = target.closest<HTMLElement>(".run-code, .paste-code");
    if (run !== null) {
      const code = codeOf(run);
      if (code !== null) runInTerminal?.(code, run.classList.contains("run-code"));
      return;
    }
    const link = target.closest<HTMLAnchorElement>("a[data-file-path]");
    // With a modifier key the browser opens the link in a new tab, as it would any other.
    if (link === null || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    const { filePath, fileLine, fileEndLine } = link.dataset;
    openFile({
      path: filePath!,
      line: fileLine ? Number(fileLine) : null,
      endLine: fileEndLine ? Number(fileEndLine) : null,
    });
  };

  return (
    <div ref={element} className={`prose ${className}`} onClick={onClick} dangerouslySetInnerHTML={{ __html: html }} />
  );
});

/** Copy the code block a copy button belongs to, and let the button say so for a moment. */
/** The code of the block a button belongs to. */
function codeOf(button: HTMLElement): string | null {
  return button.closest(".code-block-frame")?.querySelector("code")?.textContent ?? null;
}

async function copyCodeBlock(button: HTMLElement): Promise<void> {
  const code = button.closest(".code-block-frame")?.querySelector("code");
  if (!code) return;
  let outcome = "copied";
  try {
    await navigator.clipboard.writeText(code.textContent ?? "");
  } catch {
    // No clipboard access (the page is not served from localhost or over HTTPS):
    // select the code instead, so that Ctrl/Cmd+C copies it.
    window.getSelection()?.selectAllChildren(code);
    outcome = "selected";
  }
  button.dataset.outcome = outcome;
  window.setTimeout(() => delete button.dataset.outcome, COPIED_MS);
}
