"""Interactive widgets (ipywidgets): relaying between the kernel and browsers.

A widget lives in two places: a Python object in the kernel and a view in the
browser. They stay in sync through "comm" messages. In Jupyter the browser
talks to the kernel directly; here the kernel sits behind the Workspace server,
so `WidgetRelay` passes comm messages on in both directions.

Two jobs cannot be passed on:

- The `Output` widget (which `interact` and `with output:` are built on) asks
  its *frontend* to capture whatever a given request prints. Only this server
  sees those messages, so the relay does the capturing.
- A browser that connects late (a reload, a second tab) has missed the messages
  that created the widgets, and the kernel cannot be asked while it is busy
  running a cell. So the relay keeps each widget's current state and can
  describe every open widget at any time.
"""

import base64
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import outputs
from .kernel import Kernel, Message

Event = dict[str, Any]
# Where a binary value sits inside a widget's state, e.g. ("value",) or ("layers", 0, "data").
BufferPath = tuple[Any, ...]


@dataclass
class _Widget:
    """What the relay knows about one open comm."""

    target_name: str
    metadata: dict[str, Any]
    state: dict[str, Any] = field(default_factory=dict)
    # Binary parts of the state, which travel beside the JSON.
    buffers: dict[BufferPath, bytes] = field(default_factory=dict)
    # For an Output widget: the request whose output it captures ("" for none), and what it shows.
    captured_request: str = ""
    contents: outputs.Folder | None = None
    # Captured output the kernel's copy of the widget has not been told about yet.
    kernel_is_behind: bool = False

    def merge(self, data: dict[str, Any], buffers: list[bytes]) -> None:
        """Apply a state update as the kernel sent it."""
        state = data.get("state", {})
        paths = [tuple(path) for path in data.get("buffer_paths", [])]
        # A key that is set again replaces whatever binary values it held before.
        self.buffers = {path: value for path, value in self.buffers.items() if path[0] not in state}
        self.state.update(state)
        self.buffers.update(zip(paths, buffers, strict=False))

    def as_open_event(self, comm_id: str) -> Event:
        """A `comm_open` message that creates the widget in its current state."""
        paths = list(self.buffers)
        data = {"state": self.state, "buffer_paths": [list(path) for path in paths]}
        content = {"comm_id": comm_id, "target_name": self.target_name, "data": data}
        return _comm_event("comm_open", content, self.metadata, [self.buffers[path] for path in paths])


class WidgetRelay:
    def __init__(self, kernel: Kernel, broadcast: Callable[[Event], None]):
        self._kernel = kernel
        self._broadcast = broadcast
        self._widgets: dict[str, _Widget] = {}
        kernel.on_comm = self.from_kernel
        kernel.on_stray_output = self._on_stray_output

    def reset(self) -> None:
        """Forget all widgets (the kernel restarted, so they no longer exist)."""
        self._widgets.clear()

    def open_widgets(self) -> list[Event]:
        """Every open widget as a `comm_open` event, for a browser that has just connected."""
        return [widget.as_open_event(comm_id) for comm_id, widget in self._widgets.items()]

    # ---- kernel -> browsers ----

    def from_kernel(self, message: Message) -> None:
        kind, content = message["msg_type"], message["content"]
        comm_id = content.get("comm_id", "")
        data = content.get("data", {})
        buffers = [bytes(buffer) for buffer in message.get("buffers") or []]

        if kind == "comm_open":
            self._widgets[comm_id] = _Widget(content.get("target_name", ""), message.get("metadata", {}))
        widget = self._widgets.get(comm_id)
        if kind == "comm_close":
            self._widgets.pop(comm_id, None)
        elif widget and (kind == "comm_open" or data.get("method") in ("update", "echo_update")):
            widget.merge(data, buffers)
            self._follow_capture(comm_id, widget, data.get("state", {}))

        self._broadcast(_comm_event(kind, content, message.get("metadata", {}), buffers))

    def _follow_capture(self, comm_id: str, widget: _Widget, changed: dict[str, Any]) -> None:
        """Track the two properties of an Output widget that capturing depends on."""
        if "outputs" in changed and not widget.kernel_is_behind:
            widget.contents = outputs.Folder([dict(output) for output in changed["outputs"]])
        if "msg_id" in changed:
            widget.captured_request = changed["msg_id"]
            if not widget.captured_request and widget.kernel_is_behind:
                # Capturing is over: now tell the kernel's copy what the widget shows.
                # Doing it per message would have the kernel echo every intermediate state.
                widget.kernel_is_behind = False
                self._kernel.send_comm("comm_msg", _outputs_update(comm_id, widget), [])

    def capture(self, message: Message) -> bool:
        """Give an output message to the Output widget that captures it, if one does.

        Returns True if a widget took the message, so the cell must not show it too.
        """
        request = message["parent_header"].get("msg_id")
        found = next(
            ((i, w) for i, w in self._widgets.items() if request and w.captured_request == request), None
        )
        if found is None:
            return False
        comm_id, widget = found
        if widget.contents is None:
            widget.contents = outputs.Folder([])
        if widget.contents.apply(message):
            update = _outputs_update(comm_id, widget)
            widget.state["outputs"] = update["data"]["state"]["outputs"]
            widget.kernel_is_behind = True
            self._broadcast(_comm_event("comm_msg", update, {}, []))
        return True

    def _on_stray_output(self, message: Message) -> None:
        """Output that no cell produced can only be meant for a widget; otherwise it is dropped."""
        self.capture(message)

    # ---- browsers -> kernel ----

    def from_browser(self, msg_type: str, content: dict[str, Any], buffers: list[str]) -> None:
        self._kernel.send_comm(msg_type, content, [base64.b64decode(buffer) for buffer in buffers])


def _comm_event(
    msg_type: str, content: dict[str, Any], metadata: dict[str, Any], buffers: list[bytes]
) -> Event:
    encoded = [base64.b64encode(buffer).decode() for buffer in buffers]
    return {
        "type": "comm",
        "msg_type": msg_type,
        "content": content,
        "metadata": metadata,
        "buffers": encoded,
    }


def _outputs_update(comm_id: str, widget: _Widget) -> dict[str, Any]:
    """The comm message that sets an Output widget's content to what was captured."""
    assert widget.contents is not None
    shown = [{k: v for k, v in output.items() if k != "display_id"} for output in widget.contents.outputs]
    return {"comm_id": comm_id, "data": {"method": "update", "state": {"outputs": shown}, "buffer_paths": []}}
