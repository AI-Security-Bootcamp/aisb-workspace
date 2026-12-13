import { memo, type MouseEvent, useEffect, useMemo, useRef } from "react";
import { useOpenFile } from "../context";
import { typesetMath } from "../math";
import { renderMarkdown } from "./render";

interface MarkdownProps {
  source: string;
  className?: string;
}

/** Rendered Markdown. Links to files next to the lab open in the file viewer. */
export const Markdown = memo(function Markdown({ source, className = "" }: MarkdownProps) {
  const openFile = useOpenFile();
  const element = useRef<HTMLDivElement>(null);
  const { html, hasMath } = useMemo(() => renderMarkdown(source), [source]);

  useEffect(() => {
    if (hasMath && element.current) void typesetMath(element.current);
  }, [html, hasMath]);

  const onClick = (event: MouseEvent) => {
    const link = (event.target as Element).closest<HTMLAnchorElement>("a[data-file-path]");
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
