// The server's lint findings (ruff) as squiggles in the editor.

import { type Diagnostic as EditorDiagnostic, setDiagnostics } from "@codemirror/lint";
import type { Text } from "@codemirror/state";
import type { EditorView } from "@codemirror/view";
import type { Diagnostic } from "../protocol";

/** A zero-based line and column as an offset, clamped: findings can lag behind the text by a moment. */
function offsetAt(doc: Text, line: number, column: number): number {
  const target = doc.line(Math.min(Math.max(line + 1, 1), doc.lines));
  return Math.min(target.from + Math.max(column, 0), target.to);
}

export function showDiagnostics(view: EditorView, diagnostics: readonly Diagnostic[]): void {
  const doc = view.state.doc;
  const marks: EditorDiagnostic[] = diagnostics.map((finding) => {
    const from = offsetAt(doc, finding.line, finding.column);
    // Mark at least one character, or the finding would be invisible.
    const to = Math.max(offsetAt(doc, finding.end_line, finding.end_column), Math.min(from + 1, doc.length));
    return { from, to, severity: finding.severity, message: finding.message, source: `ruff ${finding.code}` };
  });
  view.dispatch(setDiagnostics(view.state, marks));
}
