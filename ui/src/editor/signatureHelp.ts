// Signature help: while the cursor is inside a call's parentheses, a tooltip
// above the call shows the function's parameters, with the one being typed in
// bold, and the first paragraph of its documentation.

import { syntaxTree } from "@codemirror/language";
import { type EditorState, type Extension, Prec, StateEffect, StateField } from "@codemirror/state";
import { EditorView, keymap, showTooltip, type Tooltip, ViewPlugin, type ViewUpdate } from "@codemirror/view";
import type { SignatureReply } from "../protocol";

/** Asks for the signatures of the call at `cursor`; null if there is no answer. */
export type SignatureSource = (code: string, cursor: number) => Promise<SignatureReply | null>;

/** Waits this long after the last keystroke or cursor move before asking (ms). */
const DELAY_MS = 150;

const setSignature = StateEffect.define<Tooltip | null>();

const signatureTooltip = StateField.define<Tooltip | null>({
  create: () => null,
  update(tooltip, transaction) {
    for (const effect of transaction.effects) if (effect.is(setSignature)) return effect.value;
    // Typing moves the call it is anchored to.
    return tooltip && transaction.docChanged ? { ...tooltip, pos: transaction.changes.mapPos(tooltip.pos) } : tooltip;
  },
  provide: (field) => showTooltip.from(field),
});

/** Signature help for an editor; `source` is read when needed, so it may change. */
export function signatureHelp(source: () => SignatureSource | undefined): Extension {
  const asker = ViewPlugin.fromClass(
    class {
      private timer: number | undefined;
      /** Counts requests, so that an answer to an older one is dropped. */
      private asked = 0;

      constructor(private readonly view: EditorView) {}

      update(update: ViewUpdate) {
        if (update.docChanged || update.selectionSet || update.focusChanged) this.schedule();
      }

      destroy() {
        window.clearTimeout(this.timer);
      }

      private schedule() {
        window.clearTimeout(this.timer);
        // Also when there is nothing to ask: an editor may not be changed during its own update.
        this.timer = window.setTimeout(() => void this.ask(), DELAY_MS);
      }

      private async ask() {
        const { state } = this.view;
        const selection = state.selection.main;
        const call = this.view.hasFocus && selection.empty ? callAt(state, selection.head) : null;
        const ask = source();
        const asked = ++this.asked;
        if (call === null || ask === undefined) {
          this.show(null);
          return;
        }
        const reply = await ask(state.doc.toString(), selection.head);
        // The participant has typed or moved on: a newer request will answer.
        if (asked !== this.asked) return;
        const signature = reply?.signatures[0];
        this.show(signature ? { pos: call, above: true, create: () => ({ dom: render(signature) }) } : null);
      }

      private show(tooltip: Tooltip | null) {
        if (tooltip === null && this.view.state.field(signatureTooltip) === null) return;
        this.view.dispatch({ effects: setSignature.of(tooltip) });
      }
    },
  );
  const closeOnEscape = Prec.highest(
    keymap.of([
      {
        key: "Escape",
        run: (view) => {
          if (view.state.field(signatureTooltip) === null) return false;
          view.dispatch({ effects: setSignature.of(null) });
          return true;
        },
      },
    ]),
  );
  return [signatureTooltip, asker, closeOnEscape];
}

/**
 * Where the call the cursor is in starts (its opening parenthesis), or null
 * outside a call. In nested calls this is the innermost one.
 */
export function callAt(state: EditorState, position: number): number | null {
  for (let node = syntaxTree(state).resolveInner(position, -1); node.parent !== null; node = node.parent) {
    if (node.name !== "ArgList") continue;
    const closed = state.sliceDoc(node.to - 1, node.to) === ")";
    // Right after the closing parenthesis the cursor has left this call (it may be in an outer one).
    if (position > node.from && (position < node.to || !closed)) return node.from;
  }
  return null;
}

/** `tool(x: int, flag: bool=False) -> int` with the active parameter in bold, then the documentation. */
function render(signature: SignatureReply["signatures"][number]): HTMLElement {
  const box = document.createElement("div");
  box.className = "signature-help";
  const line = box.appendChild(document.createElement("div"));
  line.className = "signature-label";

  const { label, params, active } = signature;
  let at = label.indexOf("(") + 1;
  line.append(label.slice(0, at));
  params.forEach((param, index) => {
    const start = label.indexOf(param, at);
    if (start < 0) return;
    line.append(label.slice(at, start));
    const part = line.appendChild(document.createElement(index === active ? "strong" : "span"));
    part.textContent = param;
    at = start + param.length;
  });
  line.append(label.slice(at));

  if (signature.doc) {
    const doc = box.appendChild(document.createElement("div"));
    doc.className = "signature-doc";
    doc.textContent = signature.doc;
  }
  return box;
}
