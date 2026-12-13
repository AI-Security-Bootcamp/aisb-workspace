// Completion and hover documentation for Python cells, answered by the lab's
// own kernel rather than a separate language server: the kernel knows the live
// variables, so `df.` completes with the columns the participant just loaded.

import { type CompletionContext, type CompletionResult } from "@codemirror/autocomplete";
import { globalCompletion, localCompletionSource } from "@codemirror/lang-python";
import type { Extension } from "@codemirror/state";
import { hoverTooltip } from "@codemirror/view";
import { stripAnsi } from "../ansi";
import type { CompletionReply, InspectReply } from "../protocol";
import { VIEW_SOURCE_KEY, type ViewSource } from "./viewSource";

/** How the editor asks the kernel. Each resolves to null if the kernel cannot answer now. */
export interface KernelHelp {
  complete(code: string, cursor: number): Promise<CompletionReply | null>;
  inspect(code: string, cursor: number): Promise<InspectReply | null>;
  /** Opens the file that defines a name; without it the editor offers no "View source". */
  viewSource?: ViewSource;
}

/** The kernel is busy while a cell runs; do not keep the editor waiting for it. */
const COMPLETION_TIMEOUT_MS = 1200;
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

/** A completion source: the kernel first, CodeMirror's static Python completion as the fallback. */
export function kernelCompletion(help: () => KernelHelp | undefined) {
  async function fromKernelOrStatic(context: CompletionContext): Promise<CompletionResult | null> {
    if (!context.explicit && !context.matchBefore(/[\w.]$/)) return null;
    const kernel = help();
    if (kernel) {
      const timeout = new Promise<null>((resolve) => window.setTimeout(() => resolve(null), COMPLETION_TIMEOUT_MS));
      const reply = await Promise.race([kernel.complete(context.state.doc.toString(), context.pos), timeout]);
      if (context.aborted) return null;
      if (reply && reply.matches.length > 0 && reply.start !== undefined) {
        return {
          from: reply.start,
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
