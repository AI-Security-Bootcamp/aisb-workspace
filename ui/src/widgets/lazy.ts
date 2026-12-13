// The door to the widget library. ipywidgets' browser side is large, so it is
// fetched when the first widget appears; until then only the comm layer
// (comms.ts) is on the page.

import type { CommHub } from "./comms";
import type { WidgetManager } from "./manager";

let comms: CommHub | null = null;
let manager: Promise<WidgetManager> | null = null;

/** Called once, when the page starts: the comms the widgets will talk over. */
export function connectWidgets(to: CommHub): void {
  comms = to;
}

/** The widget manager, loading the widget library first if this is the first call. */
export function widgetManager(): Promise<WidgetManager> {
  manager ??= import("./manager").then(({ WidgetManager }) => {
    if (comms === null) throw new Error("Widgets are not connected to a Workspace.");
    return new WidgetManager(comms);
  });
  return manager;
}
