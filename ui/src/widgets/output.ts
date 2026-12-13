// The Output widget (`ipywidgets.Output`, which `interact`, tqdm's notebook bar
// and rich's live display are built on): a widget whose content is a list of
// cell outputs. They are drawn by the same renderers as a cell's own outputs,
// so a plot or a table looks the same in both places.
//
// The server does the capturing (docs/PROTOCOL.md, "Widgets"): all this view
// sees is the model's `outputs` changing.

import { DOMWidgetView } from "@jupyter-widgets/base";
import { OutputModel as OutputModelBase } from "@jupyter-widgets/output";
import type { KernelMessage } from "@jupyterlab/services";
import { OutputRenderer } from "../outputs/jupyter";
import type { Output } from "../protocol";

export class OutputModel extends OutputModelBase {
  defaults(): Backbone.ObjectHash {
    return { ...super.defaults(), msg_id: "", outputs: [] };
  }

  /**
   * Echoes of `outputs` are ignored. What an Output widget shows is decided by
   * the server, which captures the output and tells us directly; it also tells
   * the kernel once capturing ends, and the kernel echoes that back. By the
   * time such an echo arrives the widget may show something newer (a slider of
   * `interact` dragged on), which the echo must not replace.
   */
  _handle_comm_msg(message: KernelMessage.ICommMsgMsg): Promise<void> {
    const data = message.content.data as { method?: string; state?: Record<string, unknown> };
    if (data.method === "echo_update" && data.state !== undefined) {
      const rest = { ...data.state };
      delete rest.outputs;
      if (Object.keys(rest).length === 0) return Promise.resolve();
      data.state = rest;
    }
    return super._handle_comm_msg(message);
  }
}

interface DrawnOutput {
  host: HTMLElement;
  renderer: OutputRenderer;
  /** What was last drawn, as JSON: an output that did not change is left alone. */
  drawn: string;
}

export class OutputView extends DOMWidgetView {
  private readonly drawnOutputs: DrawnOutput[] = [];
  private drawing = false;
  private redrawWanted = false;

  render(): void {
    super.render();
    this.el.classList.add("jupyter-widgets", "widget-output");
    this.listenTo(this.model, "change:outputs", () => void this.draw());
    void this.draw();
  }

  remove(): void {
    for (const output of this.drawnOutputs) output.renderer.dispose();
    this.drawnOutputs.length = 0;
    super.remove();
  }

  /**
   * Bring what is drawn in line with the model, changing as little as possible:
   * a live display rewrites its one output many times a second, and must not flicker.
   * If the model changes again while drawing, only its latest state is drawn next.
   */
  private async draw(): Promise<void> {
    if (this.drawing) {
      this.redrawWanted = true;
      return;
    }
    this.drawing = true;
    try {
      // The renderers need a place in the page, which a new view (or one inside a box) gets a moment later.
      await this.displayed;
      do {
        this.redrawWanted = false;
        await this.drawOnce((this.model.get("outputs") ?? []) as Output[]);
      } while (this.redrawWanted);
    } catch (error) {
      console.warn("Could not draw a widget's output", error);
    } finally {
      this.drawing = false;
    }
  }

  private async drawOnce(outputs: Output[]): Promise<void> {
    for (const surplus of this.drawnOutputs.splice(outputs.length)) {
      surplus.renderer.dispose();
      surplus.host.remove();
    }
    for (const [index, output] of outputs.entries()) {
      const json = JSON.stringify(output);
      let slot = this.drawnOutputs[index];
      if (slot === undefined) {
        const host = document.createElement("div");
        host.className = "output";
        this.el.appendChild(host);
        slot = { host, renderer: new OutputRenderer(host), drawn: "" };
        this.drawnOutputs.push(slot);
      }
      if (slot.drawn === json) continue;
      slot.drawn = json;
      await slot.renderer.render(output);
    }
  }
}
