// The widget manager: keeps the browser's copy of every ipywidgets model and
// makes the views that draw them. Built on ipywidgets' own manager base class;
// what is ours is the connection (comms over the Workspace WebSocket instead of
// a direct Jupyter connection) and the choice of widget libraries.
//
// Import this module with `import()` only (see lazy.ts): it pulls in ipywidgets.

import * as baseWidgets from "@jupyter-widgets/base";
import type { DOMWidgetView, WidgetModel, WidgetView } from "@jupyter-widgets/base";
import { ManagerBase } from "@jupyter-widgets/base-manager";
import type { KernelMessage } from "@jupyterlab/services";
import type { Comm, CommHub, CommMessage } from "./comms";
import { provideMathJaxHub } from "./mathjaxHub";

// Not `widgets.css`: that one also sets JupyterLab's light theme on the whole page.
import "@jupyter-widgets/base/css/index.css";
import "@jupyter-widgets/controls/css/widgets-base.css";
import "../styles/widgets.css";

type WidgetModule = Record<string, unknown>;

/**
 * The widget libraries this interface can show, by the module name a widget
 * declares. To support another library, add it here. A widget from any other
 * module is shown as its text.
 */
const WIDGET_LIBRARIES: Record<string, () => Promise<WidgetModule>> = {
  "@jupyter-widgets/base": async () => baseWidgets as unknown as WidgetModule,
  "@jupyter-widgets/controls": () => import("@jupyter-widgets/controls"),
  "@jupyter-widgets/output": () => import("./output"),
};

/** A widget cannot be shown (its library is not supported, or it failed to build). */
export class WidgetUnavailable extends Error {}

interface WidgetState {
  _model_name: string;
  _model_module: string;
  _model_module_version: string;
  [name: string]: unknown;
}

export class WidgetManager extends ManagerBase {
  /** Ids of widgets that exist but cannot be shown: from a library we do not have, or built on one that is. */
  private readonly unsupported = new Set<string>();
  /** Every model on its way or built, by id; a model that failed to build stays here as a rejected promise. */
  private readonly models = new Map<string, Promise<WidgetModel>>();
  /** Callbacks of those waiting for a model that is not known yet, by model id. */
  private readonly waiting = new Map<string, Set<() => void>>();

  constructor(private readonly comms: CommHub) {
    super();
    provideMathJaxHub();
    comms.listen((comm, message) => this.opened(comm, message));
  }

  // ---- for whoever shows a widget ----

  /**
   * The model with this id: now if it is known, otherwise whenever the kernel
   * opens it (or the page learns of it while catching up). Rejects with `WidgetUnavailable` if it can
   * never be shown, and with the signal's reason if aborted.
   */
  async modelWhenKnown(id: string, signal: AbortSignal): Promise<WidgetModel> {
    for (;;) {
      if (this.unsupported.has(id))
        throw new WidgetUnavailable(`Widget ${id} is from a library Workspace cannot show.`);
      const model = this.models.get(id);
      if (model !== undefined) return model;
      await this.registration(id, signal);
    }
  }

  /** A view of the model, or `WidgetUnavailable` if its view comes from a library we do not have. */
  async viewOf(model: WidgetModel): Promise<DOMWidgetView> {
    const module = String(model.get("_view_module"));
    const name = String(model.get("_view_name"));
    if (!(await this.hasClass(module, name))) throw new WidgetUnavailable(`No view ${name} in ${module}.`);
    return this.create_view(model as never);
  }

  // ---- what the base class asks of a manager ----

  protected async loadClass(className: string, moduleName: string): Promise<typeof WidgetModel | typeof WidgetView> {
    const load = WIDGET_LIBRARIES[moduleName];
    const widgetClass = load === undefined ? undefined : (await load())[className];
    if (widgetClass === undefined) throw new WidgetUnavailable(`No ${className} in ${moduleName}.`);
    return widgetClass as typeof WidgetModel | typeof WidgetView;
  }

  protected async _create_comm(
    targetName: string,
    modelId?: string,
    data?: unknown,
    metadata?: unknown,
  ): Promise<Comm> {
    const comm = this.comms.attach(targetName, modelId);
    // Only a comm that is new on this side is announced; one for an existing widget just joins in.
    if (data !== undefined || metadata !== undefined) comm.open(data);
    return comm;
  }

  /** The base class would ask this to restore widgets itself; we are told about them instead (CommHub.catchUp). */
  protected _get_comm_info(): Promise<Record<string, never>> {
    return Promise.resolve({});
  }

  /** Keep track of the model ourselves, and tell those waiting for it that it is on its way. */
  override register_model(modelId: string, modelPromise: Promise<WidgetModel>): void {
    this.models.set(modelId, modelPromise);
    modelPromise.then(
      (model) => model.once("destroy", () => this.models.get(modelId) === modelPromise && this.models.delete(modelId)),
      () => undefined, // whoever asks for the model is told; nothing to do here
    );
    // The base class chains onto the promise it is given without handling a failure, which
    // the browser would report as an error of the page. So it gets one that cannot fail.
    super.register_model(
      modelId,
      modelPromise.catch(() => new Promise<WidgetModel>(() => undefined)),
    );
    this.resumeThoseWaitingFor(modelId);
  }

  // ---- internals ----

  /** The kernel opened a widget comm. */
  private opened(comm: Comm, message: CommMessage): void {
    const state = (message.content.data as { state?: Partial<WidgetState> } | undefined)?.state;
    if (state === undefined || !this.canBuild(state)) {
      this.giveUpOn(comm);
      return;
    }
    // The base class reports a failure on the console; nothing more to do about one here.
    this.handle_comm_open(comm, message as unknown as KernelMessage.ICommOpenMsg).catch(() => comm.giveUp());
  }

  /** Whether a widget with this state is from a library we have, and so is every widget it is built on. */
  private canBuild(state: Partial<WidgetState>): boolean {
    if (state._model_module === undefined || !(state._model_module in WIDGET_LIBRARIES)) return false;
    return !referencedModels(state).some((id) => this.unsupported.has(id));
  }

  private giveUpOn(comm: Comm): void {
    comm.giveUp();
    this.unsupported.add(comm.comm_id);
    this.resumeThoseWaitingFor(comm.comm_id);
  }

  private resumeThoseWaitingFor(id: string): void {
    const callbacks = this.waiting.get(id);
    this.waiting.delete(id);
    callbacks?.forEach((resume) => resume());
  }

  /** Resolves when a model with this id is registered or given up on; rejects when aborted. */
  private registration(id: string, signal: AbortSignal): Promise<void> {
    return new Promise((resolve, reject) => {
      const callbacks = this.waiting.get(id) ?? new Set();
      this.waiting.set(id, callbacks);
      const abort = () => {
        callbacks.delete(resolve);
        if (callbacks.size === 0 && this.waiting.get(id) === callbacks) this.waiting.delete(id);
        reject(signal.reason);
      };
      if (signal.aborted) {
        abort();
        return;
      }
      callbacks.add(resolve);
      signal.addEventListener("abort", abort, { once: true });
    });
  }

  private async hasClass(moduleName: string, className: string): Promise<boolean> {
    const load = WIDGET_LIBRARIES[moduleName];
    return load !== undefined && className in (await load());
  }
}

/** The ids of the widgets a state refers to: a box's children, a widget's layout and style. */
function referencedModels(value: unknown): string[] {
  if (typeof value === "string") return value.startsWith("IPY_MODEL_") ? [value.slice("IPY_MODEL_".length)] : [];
  if (Array.isArray(value)) return value.flatMap(referencedModels);
  if (typeof value === "object" && value !== null) return Object.values(value).flatMap(referencedModels);
  return [];
}
