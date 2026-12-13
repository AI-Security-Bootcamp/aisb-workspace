import { memo, type MouseEvent, useEffect, useMemo, useRef } from "react";
import { useOpenFile, useRevealCell } from "../context";
import { typesetMath } from "../math";
import { renderMarkdown } from "./render";

interface MarkdownProps {
  source: string;
  className?: string;
  /** Draw mentions of cells (`cell:c07`) as chips that lead to the cell: for the assistant's messages. */
  cellMentions?: boolean;
  /** Set to false while the text is still being written, so half an equation is not typeset. */
  typeset?: boolean;
}

/** Rendered Markdown. Links to files next to the lab open in the file viewer. */
export const Markdown = memo(function Markdown(props: MarkdownProps) {
  const { source, className = "", cellMentions = false, typeset = true } = props;
  const openFile = useOpenFile();
  const revealCell = useRevealCell();
  const element = useRef<HTMLDivElement>(null);
  const { html, hasMath } = useMemo(() => renderMarkdown(source, { cellMentions }), [source, cellMentions]);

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
