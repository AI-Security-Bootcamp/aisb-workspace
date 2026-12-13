// Completion and hover documentation for Python cells, answered by the lab's
// own kernel rather than a separate language server: the kernel knows the live
// variables, so `df.` completes with the columns the participant just loaded.

import { type CompletionContext, type CompletionResult } from "@codemirror/autocomplete";
import { globalCompletion, localCompletionSource } from "@codemirror/lang-python";
import { ensureSyntaxTree, syntaxTree } from "@codemirror/language";
import type { EditorState, Extension } from "@codemirror/state";
import { hoverTooltip } from "@codemirror/view";
import { stripAnsi } from "../ansi";
import type { CompletionReply, InspectReply } from "../protocol";
import type { SignatureSource } from "./signatureHelp";
import { VIEW_SOURCE_KEY, type ViewSource } from "./viewSource";

/**
 * How the editor asks for help. The server answers from the live kernel, or
 * from the code while the kernel cannot (it is running a cell, or the name has
 * not been run yet). Each resolves to null if there is no answer (no connection).
 */
export interface KernelHelp {
  complete(code: string, cursor: number): Promise<CompletionReply | null>;
  inspect(code: string, cursor: number): Promise<InspectReply | null>;
  /** The parameters of the call being typed; without it the editor shows no signature help. */
  signature?: SignatureSource;
  /** Opens the file that defines a name; without it the editor offers no "View source". */
  viewSource?: ViewSource;
}

const HOVER_DOC_LINES = 24;

/** Jedi's type names (as the kernel reports them) to CodeMirror's completion icons. */
const COMPLETION_ICONS: Record<string, string> = {
  function: "function",
  class: "class",
  module: "namespace",
  instance: "variable",
  statement: "variable",
  keyword: "keyword",
  param: "variable",
  property: "property",
};

/** How long to wait for the parser when deciding whether the cursor is in a comment (ms). */
const PARSE_BUDGET_MS = 20;

/** Whether `position` is inside a comment or the text of a string: places where code is not being written. */
export function inCommentOrString(state: EditorState, position: number): boolean {
  const tree = ensureSyntaxTree(state, position, PARSE_BUDGET_MS) ?? syntaxTree(state);
  for (
    let node: ReturnType<typeof tree.resolveInner> | null = tree.resolveInner(position, -1);
    node;
    node = node.parent
  ) {
    // The braces of an f-string hold code again.
    if (node.name === "FormatReplacement") return false;
    if (node.name === "Comment" || node.name === "String" || node.name === "FormatString") return true;
  }
  return false;
}

/**
 * Whether suggestions should come up by themselves at `position` (as opposed
 * to on Ctrl+Space): while a name or an attribute is being typed, in code.
 * In a comment the list would only get in the way of Enter.
 */
export function completesUnasked(state: EditorState, position: number): boolean {
  const typed = state.sliceDoc(Math.max(0, position - 1), position);
  return /[\w.]/.test(typed) && !inCommentOrString(state, position);
}

/**
 * Whether the kernel's answer is worth showing. One that starts at the cursor
 * completes nothing that was typed: it lists every name there is, which is
 * wanted after a dot (`os.`) or when asked for, and is noise anywhere else.
 */
export function wantsKernelMatches(state: EditorState, position: number, start: number, explicit: boolean): boolean {
  return explicit || start < position || state.sliceDoc(Math.max(0, position - 1), position) === ".";
}

/** A completion source: the kernel first, CodeMirror's static Python completion as the fallback. */
export function kernelCompletion(help: () => KernelHelp | undefined) {
  async function fromKernelOrStatic(context: CompletionContext): Promise<CompletionResult | null> {
    if (!context.explicit && !completesUnasked(context.state, context.pos)) return null;
    const kernel = help();
    if (kernel) {
      const reply = await kernel.complete(context.state.doc.toString(), context.pos);
      if (context.aborted) return null;
      const start = reply?.start;
      const wanted = start !== undefined && wantsKernelMatches(context.state, context.pos, start, context.explicit);
      if (reply && wanted && reply.matches.length > 0) {
        return {
          from: start,
          to: reply.end,
          options: reply.matches.map((label, index) => ({
            label,
            type: COMPLETION_ICONS[reply.types?.[index] ?? ""],
          })),
          validFor: /^\w*$/,
        };
      }
    }
    return (await localCompletionSource(context)) ?? (await globalCompletion(context));
  }

  return async (context: CompletionContext): Promise<CompletionResult | null> => {
    const result = await fromKernelOrStatic(context);
    if (!result) return null;
    // Offering exactly what is already typed only gets in the way of Enter.
    const typed = context.state.sliceDoc(result.from, context.pos);
    const options = result.options.filter((option) => option.label !== typed);
    return options.length > 0 ? { ...result, options } : null;
  };
}

/**
 * Hovering a name shows what the kernel knows about it: signature and
 * docstring, and under them a way to its source.
 */
export function kernelHoverDocs(help: () => KernelHelp | undefined): Extension {
  return hoverTooltip(async (view, position) => {
    const word = view.state.wordAt(position);
    const kernel = help();
    if (!word || !kernel) return null;
    const reply = await kernel.inspect(view.state.doc.toString(), position);
    if (!reply?.found || !reply.text) return null;
    const text = stripAnsi(reply.text).split("\n").slice(0, HOVER_DOC_LINES).join("\n");
    return {
      pos: word.from,
      end: word.to,
      above: true,
      create(view) {
        const dom = document.createElement("div");
        const docs = dom.appendChild(document.createElement("pre"));
        docs.className = "hover-docs";
        docs.textContent = text;
        if (kernel.viewSource) dom.append(viewSourceLink(kernel.viewSource, () => view.state.doc.toString(), position));
        return { dom };
      },
    };
  });
}

/** The line under the documentation: "View source", which gives way to a few words if there is no file to show. */
function viewSourceLink(viewSource: ViewSource, code: () => string, position: number): HTMLElement {
  const line = document.createElement("div");
  line.className = "hover-actions";
  const link = line.appendChild(document.createElement("button"));
  link.type = "button";
  link.className = "link";
  link.textContent = "View source";
  link.title = `Open the file that defines this (${VIEW_SOURCE_KEY}+click on the name does the same)`;
  link.addEventListener("click", () => {
    link.disabled = true;
    void viewSource(code(), position).then((problem) => {
      link.disabled = false;
      if (problem !== null) line.textContent = problem;
    });
  });
  return line;
}
