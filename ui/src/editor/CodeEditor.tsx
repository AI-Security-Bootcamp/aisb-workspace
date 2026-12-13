// A CodeMirror 6 editor for one cell.
//
// Python cells get completion and hover documentation from the lab's kernel
// (see kernelHelp.ts), a way to the source of a name (viewSource.ts) and lint
// findings from the server. Markdown cells get
// Markdown highlighting and wrap their lines.

import {
  acceptCompletion,
  autocompletion,
  closeBrackets,
  closeBracketsKeymap,
  closeCompletion,
  completionKeymap,
} from "@codemirror/autocomplete";
import { defaultKeymap, history, historyKeymap, indentWithTab, simplifySelection } from "@codemirror/commands";
import { markdown } from "@codemirror/lang-markdown";
import { python } from "@codemirror/lang-python";
import { bracketMatching, indentOnInput, indentUnit, syntaxHighlighting } from "@codemirror/language";
import { Annotation, EditorState, type Extension, Prec, Transaction } from "@codemirror/state";
import { highlightSelectionMatches, selectNextOccurrence } from "@codemirror/search";
import { drawSelection, EditorView, keymap, lineNumbers, placeholder, rectangularSelection } from "@codemirror/view";
import { classHighlighter } from "@lezer/highlight";
import { useEffect, useRef } from "react";
import type { Diagnostic } from "../protocol";
import { showDiagnostics } from "./diagnostics";
import { type KernelHelp, kernelCompletion, kernelHoverDocs } from "./kernelHelp";
import { signatureHelp } from "./signatureHelp";
import { changedRange } from "./textChange";
import { viewSourceOnClick } from "./viewSource";

interface CodeEditorProps {
  value: string;
  language: "python" | "markdown";
  onChange(value: string): void;
  /** Shift+Enter (`advance`: go on to the next cell) or Ctrl/Cmd+Enter. */
  onRun?(advance: boolean): void;
  onEscape?(): void;
  diagnostics?: readonly Diagnostic[];
  kernelHelp?: KernelHelp;
  placeholder?: string;
  autoFocus?: boolean;
  /** Focus the editor whenever this number changes (and is not 0). */
  focusRequest?: number;
  /** What the editor is for, read out by screen readers. */
  label: string;
}

/** Marks a change that came from outside (the server), so it is not reported back as typing. */
const fromOutside = Annotation.define<boolean>();

const NO_DIAGNOSTICS: readonly Diagnostic[] = [];

/**
 * Several cursors at once, with VS Code's gestures: Alt+click adds a cursor,
 * Alt+Shift+drag selects a column, Ctrl/Cmd+D adds the next occurrence of the
 * selection, and Escape goes back to one cursor. (Ctrl/Cmd+click, CodeMirror's
 * own gesture, opens a name's definition instead: see viewSource.ts.)
 */
const multipleCursors: Extension = [
  EditorState.allowMultipleSelections.of(true),
  EditorView.clickAddsSelectionRange.of((event) => event.altKey && !event.shiftKey),
  rectangularSelection({ eventFilter: (event) => event.altKey && event.shiftKey }),
  keymap.of([{ key: "Mod-d", run: selectNextOccurrence, preventDefault: true }]),
  // Before the cell's own Escape (leave the editor): first back to one cursor.
  Prec.highest(
    keymap.of([{ key: "Escape", run: (view) => view.state.selection.ranges.length > 1 && simplifySelection(view) }]),
  ),
];

export function CodeEditor(props: CodeEditorProps) {
  const host = useRef<HTMLDivElement>(null);
  const view = useRef<EditorView | null>(null);
  // The editor is created once; it reads the latest callbacks through this ref.
  const latest = useRef(props);
  latest.current = props;

  useEffect(() => {
    const initial = latest.current;
    const run = (editor: EditorView, advance: boolean) => {
      if (!latest.current.onRun) return false;
      closeCompletion(editor); // do not leave a suggestion list hanging over the output
      latest.current.onRun(advance);
      return true;
    };
    const cellKeys = Prec.highest(
      keymap.of([
        { key: "Shift-Enter", run: (editor) => run(editor, true) },
        { key: "Mod-Enter", run: (editor) => run(editor, false) },
        // Tab accepts a suggestion when the list is open (as in Jupyter); otherwise it indents.
        { key: "Tab", run: acceptCompletion },
        {
          key: "Escape",
          run: () => {
            if (!latest.current.onEscape) return false;
            latest.current.onEscape();
            return true;
          },
        },
      ]),
    );
    const getKernelHelp = () => latest.current.kernelHelp;
    const languageSupport =
      initial.language === "python"
        ? [
            lineNumbers(),
            python(),
            autocompletion({ override: [kernelCompletion(getKernelHelp)] }),
            kernelHoverDocs(getKernelHelp),
            signatureHelp(() => latest.current.kernelHelp?.signature),
            viewSourceOnClick(() => latest.current.kernelHelp?.viewSource),
            // Like VS Code: other uses of the name under the cursor are marked too.
            highlightSelectionMatches({ highlightWordAroundCursor: true, minSelectionLength: 2 }),
          ]
        : [markdown(), EditorView.lineWrapping];

    const editor = new EditorView({
      parent: host.current!,
      state: EditorState.create({
        doc: initial.value,
        extensions: [
          multipleCursors,
          cellKeys,
          history(),
          drawSelection(),
          indentOnInput(),
          bracketMatching(),
          closeBrackets(),
          indentUnit.of("    "),
          syntaxHighlighting(classHighlighter),
          keymap.of([...closeBracketsKeymap, ...completionKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
          languageSupport,
          initial.placeholder ? placeholder(initial.placeholder) : [],
          EditorView.contentAttributes.of({ "aria-label": initial.label }),
          EditorView.updateListener.of((update) => {
            const typed = update.transactions.some(
              (transaction) => transaction.docChanged && !transaction.annotation(fromOutside),
            );
            if (typed) latest.current.onChange(update.state.doc.toString());
          }),
        ],
      }),
    });
    view.current = editor;
    if (initial.autoFocus) editor.focus();
    return () => {
      editor.destroy();
      view.current = null;
    };
  }, []);

  // A change from outside (another tab, undo, the reference solution): update the
  // text, touching only the part that differs so the cursor stays where it was.
  useEffect(() => {
    const editor = view.current;
    if (!editor) return;
    const current = editor.state.doc.toString();
    if (props.value === current) return;
    editor.dispatch({
      changes: changedRange(current, props.value),
      // Not part of what Ctrl+Z in this editor undoes: that covers the participant's own typing
      // only. (Someone else's change is undone with the lab's Undo, outside the editor.)
      annotations: [fromOutside.of(true), Transaction.addToHistory.of(false)],
    });
  }, [props.value]);

  const diagnostics = props.diagnostics ?? NO_DIAGNOSTICS;
  // Placed only when new findings arrive: in between, CodeMirror moves the marks along with edits.
  useEffect(() => {
    if (view.current) showDiagnostics(view.current, diagnostics);
  }, [diagnostics]);

  useEffect(() => {
    if (props.focusRequest) view.current?.focus();
  }, [props.focusRequest]);

  return <div className="editor" ref={host} />;
}
