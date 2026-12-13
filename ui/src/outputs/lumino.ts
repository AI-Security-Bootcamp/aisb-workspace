import { MessageLoop } from "@lumino/messaging";
import { Widget } from "@lumino/widgets";

/**
 * Dispose a Lumino widget that was attached to the page with `Widget.attach`.
 *
 * Lumino refuses to detach a widget whose element has already left the page,
 * which is what happens when something around it is torn down first (React
 * removing a cell, a widget container removing its children). In that case the
 * detaching is done by hand, so that the widget still hears that it was detached.
 */
export function disposeAttached(widget: Widget): void {
  if (widget.isAttached && !widget.node.isConnected) {
    MessageLoop.sendMessage(widget, Widget.Msg.BeforeDetach);
    widget.node.remove();
    MessageLoop.sendMessage(widget, Widget.Msg.AfterDetach);
  }
  widget.dispose();
}
