// Draws a widget where a cell displayed one: the renderer for the
// `application/vnd.jupyter.widget-view+json` output type.

import type { DOMWidgetView } from "@jupyter-widgets/base";
import type { IRenderMime } from "@jupyterlab/rendermime";
import { Widget } from "@lumino/widgets";
import { disposeAttached } from "../outputs/lumino";
import { widgetManager } from "./lazy";

/** The output type of a displayed widget: a reference to its model. */
const WIDGET_VIEW_MIME = "application/vnd.jupyter.widget-view+json";

/** A widget that has not turned up after this long is shown as its text for the time being. */
const TEXT_AFTER_MS = 700;

/**
 * Shows the widget a display output refers to, for as long as that widget
 * lives. If the widget is not known (the output is older than the kernel, or
 * its library is not supported), the output's plain text stands in; should the
 * widget turn up later (the page caught up with the kernel), it takes over.
 */
export class WidgetViewRenderer extends Widget implements IRenderMime.IRenderer {
  private following: AbortController | null = null;

  constructor() {
    super();
    this.addClass("widget-view");
  }

  async renderModel(model: IRenderMime.IMimeModel): Promise<void> {
    const reference = model.data[WIDGET_VIEW_MIME] as { model_id?: string } | undefined;
    const text = String(model.data["text/plain"] ?? "");
    this.following?.abort();
    this.following = new AbortController();
    if (typeof reference?.model_id !== "string") {
      this.showText(text);
      return;
    }
    // Not awaited: an output is "rendered" once it has a place; the widget fills it when it can.
    void this.follow(reference.model_id, text, this.following.signal);
  }

  dispose(): void {
    this.following?.abort();
    super.dispose();
  }

  /** Show the widget whenever it exists, and step back when it is closed. */
  private async follow(modelId: string, text: string, signal: AbortSignal): Promise<void> {
    const textTimer = window.setTimeout(() => this.showText(text), TEXT_AFTER_MS);
    signal.addEventListener("abort", () => window.clearTimeout(textTimer), { once: true });
    try {
      const manager = await widgetManager();
      while (!signal.aborted) {
        const widgetModel = await manager.modelWhenKnown(modelId, signal);
        const view = await manager.viewOf(widgetModel);
        window.clearTimeout(textTimer);
        if (signal.aborted) {
          removeView(view);
          return;
        }
        this.node.textContent = "";
        Widget.attach(view.luminoWidget, this.node);
        signal.addEventListener("abort", () => removeView(view), { once: true });
        // A closed widget removes its own views; wait here until then, in case it comes back.
        await new Promise<void>((resolve) => {
          widgetModel.once("destroy", () => resolve());
          signal.addEventListener("abort", () => resolve(), { once: true });
        });
      }
    } catch {
      // Aborted, a library we do not have, or a widget that failed to build: the text stands in.
      window.clearTimeout(textTimer);
      if (!signal.aborted) this.showText(text);
    }
  }

  private showText(text: string): void {
    const pre = document.createElement("pre");
    pre.textContent = text;
    this.node.replaceChildren(pre);
  }
}

/** Take a view off the page. Its Lumino widget needs care if the page around it is already going. */
function removeView(view: DOMWidgetView): void {
  disposeAttached(view.luminoWidget);
  view.remove();
}

export const widgetViewRendererFactory: IRenderMime.IRendererFactory = {
  // "Not safe" in Jupyter's sense: only shown for outputs that are trusted, as all of ours are.
  safe: false,
  mimeTypes: [WIDGET_VIEW_MIME],
  createRenderer: () => new WidgetViewRenderer(),
};
