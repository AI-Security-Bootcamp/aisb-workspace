// "Where is this defined?" for a name in a code cell: Ctrl/Cmd+click on the
// name, or "View source" in its hover documentation, opens the file that
// defines it (a helper next to the lab, a test, a library) at the right line.

import { type Extension, StateEffect, StateField } from "@codemirror/state";
import { EditorView, showTooltip, type Tooltip } from "@codemirror/view";

/**
 * Shows the definition of the name at `position` in `code`. Resolves to null
 * once the file is on screen, or to a few words on why there is nothing to
 * show (the name is defined in the lab itself, say).
 */
export type ViewSource = (code: string, position: number) => Promise<string | null>;

const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform);
/** The key that turns a click into "view source": Cmd on a Mac (Ctrl+click is the context menu there). */
export const VIEW_SOURCE_KEY = IS_MAC ? "Cmd" : "Ctrl";

/** How long the note "no file to show" stays, unless the participant types or clicks first. */
const NOTE_MS = 4000;

const setNote = StateEffect.define<Tooltip | null>();

/** The note shown at a name whose source cannot be opened. */
const note = StateField.define<Tooltip | null>({
  create: () => null,
  update(shown, transaction) {
    for (const effect of transaction.effects) if (effect.is(setNote)) return effect.value;
    // Typing or moving the cursor means the participant has moved on.
    return transaction.docChanged || transaction.selection ? null : shown;
  },
  provide: (field) => showTooltip.from(field),
});

/** Ctrl/Cmd+click on a name opens its definition. */
export function viewSourceOnClick(viewSource: () => ViewSource | undefined): Extension {
  return [
    note,
    EditorView.domEventHandlers({
      mousedown(event, view) {
        const open = viewSource();
        if (!open || event.button !== 0 || !(IS_MAC ? event.metaKey : event.ctrlKey)) return false;
        const position = view.posAtCoords({ x: event.clientX, y: event.clientY });
        const word = position === null ? null : view.state.wordAt(position);
        if (position === null || word === null) return false;
        event.preventDefault();
        void open(view.state.doc.toString(), position).then((problem) => {
          if (problem !== null) showNote(view, word.from, word.to, problem);
        });
        return true;
      },
    }),
  ];
}

function showNote(view: EditorView, from: number, to: number, text: string): void {
  if (!view.dom.isConnected) return; // the editor was closed while the answer was on its way
  const tooltip: Tooltip = {
    pos: Math.min(from, view.state.doc.length),
    end: Math.min(to, view.state.doc.length),
    above: true,
    create() {
      const dom = document.createElement("div");
      dom.className = "source-note";
      dom.textContent = text;
      return { dom };
    },
  };
  view.dispatch({ effects: setNote.of(tooltip) });
  window.setTimeout(() => {
    const stillShown = view.dom.isConnected && view.state.field(note, false) === tooltip;
    if (stillShown) view.dispatch({ effects: setNote.of(null) });
  }, NOTE_MS);
}
