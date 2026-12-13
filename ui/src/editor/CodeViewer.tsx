// Read-only code with line numbers, for the file viewer. It can scroll to a
// range of lines and highlight it.

import { python } from "@codemirror/lang-python";
import { syntaxHighlighting } from "@codemirror/language";
import { EditorState, StateEffect, StateField } from "@codemirror/state";
import { Decoration, type DecorationSet, EditorView, lineNumbers } from "@codemirror/view";
import { classHighlighter } from "@lezer/highlight";
import { useEffect, useRef } from "react";

interface CodeViewerProps {
  text: string;
  language: "python" | "plain";
  /** Lines to scroll to and highlight, counted from 1. */
  line: number | null;
  endLine: number | null;
  label: string;
}

const highlightLines = StateEffect.define<{ from: number; to: number } | null>();
const lineHighlight = Decoration.line({ class: "cm-highlighted-line" });

const highlightedLines = StateField.define<DecorationSet>({
  create: () => Decoration.none,
  update(decorations, transaction) {
    for (const effect of transaction.effects) {
      if (!effect.is(highlightLines)) continue;
      if (effect.value === null) return Decoration.none;
      const marks = [];
      for (let line = effect.value.from; line <= effect.value.to; line++) {
        marks.push(lineHighlight.range(transaction.state.doc.line(line).from));
      }
      return Decoration.set(marks);
    }
    return decorations;
  },
  provide: (field) => EditorView.decorations.from(field),
});

export function CodeViewer({ text, language, line, endLine, label }: CodeViewerProps) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);

  useEffect(() => {
    const viewer = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: text,
        extensions: [
          EditorState.readOnly.of(true),
          EditorView.editable.of(false),
          lineNumbers(),
          syntaxHighlighting(classHighlighter),
          language === "python" ? python() : [],
          highlightedLines,
          EditorView.contentAttributes.of({ "aria-label": label, tabindex: "0" }),
        ],
      }),
    });
    view.current = viewer;
    return () => {
      viewer.destroy();
      view.current = null;
    };
  }, [text, language, label]);

  useEffect(() => {
    const viewer = view.current;
    if (!viewer) return;
    if (line === null) {
      viewer.dispatch({ effects: highlightLines.of(null) });
      return;
    }
    const lines = viewer.state.doc.lines;
    const from = Math.min(Math.max(line, 1), lines);
    const to = Math.min(Math.max(endLine ?? line, from), lines);
    viewer.dispatch({
      effects: [
        highlightLines.of({ from, to }),
        EditorView.scrollIntoView(viewer.state.doc.line(from).from, { y: "center" }),
      ],
    });
  }, [text, language, label, line, endLine]);

  return <div className="code-viewer" ref={host} />;
}
