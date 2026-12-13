"""Interactive widgets (ipywidgets): relaying between the kernel and browsers.

A widget lives in two places: a Python object in the kernel and a view in the
browser. They stay in sync through "comm" messages. In Jupyter the browser
talks to the kernel directly; here the kernel sits behind the Workspace server,
so `WidgetRelay` passes comm messages on in both directions.

One job cannot be passed on. The `Output` widget (which `interact` and
`with output:` are built on) asks its *frontend* to capture whatever a given
request prints. Only this server sees those messages, so the relay does the
capturing and tells both sides the widget's new content.
"""

import base64
from collections.abc import Callable
from typing import Any

from . import outputs
from .kernel import Kernel, Message

Event = dict[str, Any]


class WidgetRelay:
    def __init__(self, kernel: Kernel, broadcast: Callable[[Event], None]):
        self._kernel = kernel
        self._broadcast = broadcast
        # For each Output widget: the request whose output it captures, and what it shows.
        self._captured_request: dict[str, str] = {}
        self._contents: dict[str, outputs.Folder] = {}
        kernel.on_comm = self.from_kernel
        kernel.on_stray_output = self._on_stray_output

    def reset(self) -> None:
        """Forget all widgets (the kernel restarted, so they no longer exist)."""
        self._captured_request.clear()
        self._contents.clear()

    # ---- kernel -> browsers ----

    def from_kernel(self, message: Message) -> None:
        content = message["content"]
        comm_id = content.get("comm_id", "")
        if message["msg_type"] == "comm_close":
            self._captured_request.pop(comm_id, None)
            self._contents.pop(comm_id, None)
        else:
            self._track_output_widget(comm_id, content.get("data", {}).get("state", {}))
        self._broadcast(
            {
                "type": "comm",
                "msg_type": message["msg_type"],
                "content": content,
                "metadata": message.get("metadata", {}),
                "buffers": [
                    base64.b64encode(bytes(buffer)).decode() for buffer in message.get("buffers") or []
                ],
            }
        )

    def _track_output_widget(self, comm_id: str, state: dict[str, Any]) -> None:
        """Follow the two properties of an Output widget that capturing depends on."""
        if "outputs" in state:
            self._contents[comm_id] = outputs.Folder([dict(output) for output in state["outputs"]])
        if "msg_id" in state:
            if state["msg_id"]:
                self._captured_request[comm_id] = state["msg_id"]
            else:
                self._captured_request.pop(comm_id, None)

    def capture(self, message: Message) -> bool:
        """Give an output message to the Output widget that captures it, if one does.

        Returns True if a widget took the message, so the cell must not show it too.
        """
        request = message["parent_header"].get("msg_id")
        owner = next((comm for comm, captured in self._captured_request.items() if captured == request), None)
        if owner is None:
            return False
        folder = self._contents.setdefault(owner, outputs.Folder([]))
        if folder.apply(message):
            shown = [
                {key: value for key, value in output.items() if key != "display_id"}
                for output in folder.outputs
            ]
            update = {
                "comm_id": owner,
                "data": {"method": "update", "state": {"outputs": shown}, "buffer_paths": []},
            }
            # The browser draws the new content; the kernel's copy of the widget learns it too.
            self._broadcast(
                {"type": "comm", "msg_type": "comm_msg", "content": update, "metadata": {}, "buffers": []}
            )
            self._kernel.send_comm("comm_msg", update, [])
        return True

    def _on_stray_output(self, message: Message) -> None:
        """Output that no cell produced can only be meant for a widget; otherwise it is dropped."""
        self.capture(message)

    # ---- browsers -> kernel ----

    def from_browser(self, msg_type: str, content: dict[str, Any], buffers: list[str]) -> None:
        self._kernel.send_comm(msg_type, content, [base64.b64decode(buffer) for buffer in buffers])

    async def open_comms(self) -> dict[str, Any]:
        """The widgets that exist in the kernel, for a browser that has just connected."""
        return await self._kernel.comm_info()
