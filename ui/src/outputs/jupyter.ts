// Jupyter's own output renderers, so a plot, a DataFrame, HTML with scripts,
// LaTeX or JSON looks and behaves here as it does in JupyterLab.
//
// This module pulls in a large part of JupyterLab. Import it with `import()`
// only, so the page does not wait for it before showing the lab.

import { rendererFactory as jsonRendererFactory } from "@jupyterlab/json-extension";
import { MathJaxTypesetter } from "@jupyterlab/mathjax-extension";
import type { IOutput } from "@jupyterlab/nbformat";
import {
  type IRenderMime,
  OutputModel,
  RenderMimeRegistry,
  renderText,
  standardRendererFactories,
} from "@jupyterlab/rendermime";
import { Widget } from "@lumino/widgets";
import { markdownToUnsafeHtml } from "../markdown/render";
import { disposeAttached } from "./lumino";
import type { Output } from "../protocol";
import { widgetViewRendererFactory } from "../widgets/WidgetViewRenderer";

import "@jupyterlab/rendermime/style/base.css";
import "@jupyterlab/mathjax-extension/style/base.css";
import "@jupyterlab/json-extension/style/base.css";

export const latexTypesetter = new MathJaxTypesetter();

const registry = new RenderMimeRegistry({
  initialFactories: [...standardRendererFactories, jsonRendererFactory],
  latexTypesetter,
  // Nothing sanitises what the parser returns: outputs are drawn as trusted (see `render` below).
  markdownParser: { render: async (source) => markdownToUnsafeHtml(source) },
});

// A displayed widget comes with a plain-text stand-in ("IntSlider(value=5)"); the widget itself wins.
registry.addFactory(widgetViewRendererFactory, -10);

/**
 * Draws one output inside a host element, and redraws it in place when the
 * output changes (more text, a refreshed display) instead of starting over.
 */
export class OutputRenderer {
  private renderer: IRenderMime.IRenderer | null = null;
  private mimeType = "";

  constructor(private readonly host: HTMLElement) {}

  async render(output: Output): Promise<void> {
    // The outputs come from the participant's own kernel, so they are trusted,
    // exactly like the outputs of cells run in a Jupyter session: scripts in HTML run.
    const model = new OutputModel({ value: toNbformat(output), trusted: true });
    const mimeType = registry.preferredMimeType(model.data, "any");
    if (mimeType === undefined) {
      this.dispose();
      this.host.textContent = `This output has no format Workspace can show (${Object.keys(model.data).join(", ")}).`;
      return;
    }
    if (this.renderer === null || this.mimeType !== mimeType) {
      this.dispose();
      this.host.textContent = "";
      this.renderer = registry.createRenderer(mimeType);
      this.mimeType = mimeType;
      Widget.attach(this.renderer, this.host);
    }
    await this.renderer.renderModel(model);
  }

  dispose(): void {
    if (this.renderer !== null) disposeAttached(this.renderer);
    this.renderer = null;
  }
}

/** Draw text with ANSI colour codes (a traceback) into `host`. */
export async function renderAnsiText(host: HTMLElement, text: string): Promise<void> {
  host.textContent = "";
  await renderText({ host, source: text, sanitizer: registry.sanitizer });
}

/** Our outputs are nbformat plus a `display_id` the server keeps for itself. */
function toNbformat(output: Output): IOutput {
  const nbformat: Record<string, unknown> = { ...output };
  delete nbformat.display_id;
  return nbformat as IOutput;
}
