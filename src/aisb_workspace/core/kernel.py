"""The Python process that runs a lab's code: one Jupyter (IPython) kernel.

Workspace speaks the standard Jupyter kernel protocol through `jupyter_client`,
so code behaves exactly as it does in Jupyter or VS Code: rich outputs,
tracebacks, interrupts, `input()`, tab completion.

`Kernel` is the interface the rest of Workspace depends on; `JupyterKernel` is
the real implementation. Tests substitute a scripted fake.
"""

import asyncio
import contextlib
import logging
import os
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from jupyter_client.kernelspec import KernelSpec
from jupyter_client.manager import AsyncKernelManager

log = logging.getLogger(__name__)

# A Jupyter protocol message: {"msg_type": ..., "content": {...}, ...}.
Message = dict[str, Any]
MessageHandler = Callable[[Message], None]

READY_TIMEOUT = 60.0
# Completion and hover must not hang the editor.
EDITOR_REQUEST_TIMEOUT = 3.0
# After its reply, a run's last output may still be on its way; wait this long for the
# kernel to say that it is done.
OUTPUT_DRAIN_TIMEOUT = 2.0
# How often to check that the kernel process is still there.
LIVENESS_INTERVAL = 1.0
# Output handlers of finished runs are kept, because a thread or task a cell
# started can still print after the cell is done. This many runs back is enough.
HANDLERS_KEPT = 50

# Output-producing message types on the kernel's broadcast channel.
OUTPUT_MESSAGES = ("stream", "display_data", "execute_result", "error", "clear_output", "update_display_data")
COMM_MESSAGES = ("comm_open", "comm_msg", "comm_close")


class KernelError(RuntimeError):
    """The kernel could not be started; the message says what to do about it."""


class Kernel(Protocol):
    # Receives every comm message the kernel sends (interactive widgets talk over comms).
    on_comm: MessageHandler | None
    # Receives output that no run produced, e.g. from a widget's callback.
    on_stray_output: MessageHandler | None
    # Called when the kernel process ends without being asked to (a crash, or the system killing it).
    on_death: Callable[[], None] | None

    async def start(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def restart(self) -> None:
        """Discard all state and start a fresh interpreter."""
        ...

    async def interrupt(self) -> None:
        """Raise KeyboardInterrupt in whatever is running."""
        ...

    async def execute(self, code: str, on_message: MessageHandler) -> Message:
        """Run code and return the execute_reply content.

        The kernel runs one request at a time; the caller decides the order.
        `on_message` receives every output message of the run, and
        `input_request` messages when the code calls `input()`. It keeps
        receiving output the run produces after it has returned (from a thread
        it started, for example).
        """
        ...

    def send_input(self, value: str) -> None:
        """Answer the `input()` call the running code is waiting on."""
        ...

    async def complete(self, code: str, cursor: int) -> Message: ...

    async def inspect(self, code: str, cursor: int) -> Message: ...

    async def evaluate(self, expressions: dict[str, str]) -> dict[str, str | None]:
        """Evaluate expressions in the kernel without running a cell.

        Returns each expression's `repr`, or None where it raised.
        """
        ...

    def send_comm(self, msg_type: str, content: dict[str, Any], buffers: list[bytes]) -> None:
        """Send a comm message (`comm_open`, `comm_msg` or `comm_close`) to the kernel."""
        ...


# Rich (and with it Inspect's progress display) draws notebook output this many characters wide.
# Rich's own default, 115, is wider than a cell's output area, which then scrolls sideways:
# the area holds 108 characters at the notebook's full width, and 96 in a 1280-pixel window.
OUTPUT_COLUMNS = 96


def output_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """Variables for the kernel's environment that size text output to the page, unless already set."""
    return {} if "JUPYTER_COLUMNS" in environment else {"JUPYTER_COLUMNS": str(OUTPUT_COLUMNS)}


class JupyterKernel:
    def __init__(self, python: str, cwd: Path, startup_code: str = ""):
        self.on_comm: MessageHandler | None = None
        self.on_stray_output: MessageHandler | None = None
        self.on_death: Callable[[], None] | None = None
        self._python = python
        self._cwd = cwd
        # Run silently in every fresh interpreter, before any cell.
        self._startup_code = startup_code
        self._manager: AsyncKernelManager | None = None
        self._client: Any = None
        self._handlers: dict[str, MessageHandler] = {}  # request id -> where its output goes
        self._replies: dict[str, asyncio.Future[Message]] = {}
        self._finished: dict[str, asyncio.Event] = {}  # set when the kernel reports a request done
        self._tasks: list[asyncio.Task[None]] = []

    async def start(self) -> None:
        await asyncio.to_thread(self._require_ipykernel)
        manager = AsyncKernelManager()
        # Launch this exact interpreter, not whichever "python3" kernel is registered.
        manager._kernel_spec = KernelSpec(
            argv=[
                self._python,
                "-m",
                "ipykernel_launcher",
                "-f",
                "{connection_file}",
                "--log-level=ERROR",
                # Plots at 2x resolution stay sharp on high-density screens.
                "--InlineBackend.figure_format=retina",
            ],
            display_name="Python",
            language="python",
            env=output_environment(os.environ),
        )
        await manager.start_kernel(cwd=str(self._cwd))
        client = manager.client()
        client.start_channels()
        try:
            await client.wait_for_ready(timeout=READY_TIMEOUT)
        except RuntimeError as error:
            client.stop_channels()
            await manager.shutdown_kernel(now=True)
            raise KernelError(f"The Python kernel did not start: {error}") from error
        self._manager, self._client = manager, client
        self._tasks = [
            asyncio.create_task(self._read(client.get_shell_msg, self._on_reply)),
            asyncio.create_task(self._read(client.get_iopub_msg, self._on_broadcast)),
            asyncio.create_task(self._read(client.get_stdin_msg, self._on_broadcast)),
            asyncio.create_task(self._watch(manager)),
        ]
        if self._startup_code:
            await self._reply_to(client.execute(self._startup_code, silent=True, store_history=False))

    async def shutdown(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks = []
        if self._client:
            self._client.stop_channels()
        if self._manager:
            await self._manager.shutdown_kernel(now=True)
        self._manager, self._client = None, None
        self._handlers.clear()
        self._abandon_requests()

    async def restart(self) -> None:
        await self.shutdown()
        await self.start()

    async def interrupt(self) -> None:
        if self._manager:
            await self._manager.interrupt_kernel()

    async def execute(self, code: str, on_message: MessageHandler) -> Message:
        if self._client is None:
            return {"status": "aborted"}
        msg_id = self._client.execute(code, allow_stdin=True, stop_on_error=True)
        self._handlers[msg_id] = on_message
        while len(self._handlers) > HANDLERS_KEPT:
            del self._handlers[next(iter(self._handlers))]
        finished = self._finished[msg_id] = asyncio.Event()
        try:
            reply = await self._reply_to(msg_id)
            # The reply and the output travel separately; the run's output is complete
            # only once the kernel says it is idle again.
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(finished.wait(), OUTPUT_DRAIN_TIMEOUT)
            return reply
        finally:
            self._finished.pop(msg_id, None)

    def send_input(self, value: str) -> None:
        if self._client:
            self._client.input(value)

    async def complete(self, code: str, cursor: int) -> Message:
        return await self._reply_to(self._client.complete(code, cursor), EDITOR_REQUEST_TIMEOUT)

    async def inspect(self, code: str, cursor: int) -> Message:
        return await self._reply_to(
            self._client.inspect(code, cursor, detail_level=0), EDITOR_REQUEST_TIMEOUT
        )

    async def evaluate(self, expressions: dict[str, str]) -> dict[str, str | None]:
        msg_id = self._client.execute("", silent=True, store_history=False, user_expressions=expressions)
        reply = await self._reply_to(msg_id, EDITOR_REQUEST_TIMEOUT)
        results = reply.get("user_expressions", {})
        return {
            name: result["data"].get("text/plain") if result.get("status") == "ok" else None
            for name, result in results.items()
        }

    def send_comm(self, msg_type: str, content: dict[str, Any], buffers: list[bytes]) -> None:
        if self._client:
            message = self._client.session.msg(msg_type, content)
            message["buffers"] = buffers
            self._client.shell_channel.send(message)

    # ---- internals ----

    def _require_ipykernel(self) -> None:
        """Fail with instructions if this Python cannot host a kernel."""
        try:
            check = subprocess.run([self._python, "-c", "import ipykernel"], capture_output=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise KernelError(f"Cannot run the lab's Python interpreter {self._python!r}: {error}") from error
        if check.returncode != 0:
            raise KernelError(
                f"The lab's Python environment ({self._python}) has no 'ipykernel' package. "
                f"Install it with: {self._python} -m pip install ipykernel"
            )

    async def _reply_to(self, msg_id: str, timeout: float | None = None) -> Message:
        reply: asyncio.Future[Message] = asyncio.get_running_loop().create_future()
        self._replies[msg_id] = reply
        try:
            return await asyncio.wait_for(reply, timeout)
        finally:
            self._replies.pop(msg_id, None)

    def _abandon_requests(self) -> None:
        """Whatever is waiting for this interpreter will never hear back from it."""
        for reply in self._replies.values():
            if not reply.done():
                reply.set_result({"status": "aborted"})
        for finished in self._finished.values():
            finished.set()

    @staticmethod
    async def _read(receive: Callable[[], Any], handle: MessageHandler) -> None:
        """Pump one channel of the kernel connection into `handle`, forever."""
        while True:
            message = await receive()
            try:
                handle(message)
            except Exception:
                # One message we cannot handle must not silence the channel for good.
                log.exception("Could not handle a %s message from the kernel", message.get("msg_type"))

    async def _watch(self, manager: AsyncKernelManager) -> None:
        """Notice when the kernel process ends on its own (a crash, or killed for using too much memory)."""
        while await manager.is_alive():
            await asyncio.sleep(LIVENESS_INTERVAL)
        self._abandon_requests()
        if self.on_death:
            self.on_death()

    def _on_reply(self, message: Message) -> None:
        reply = self._replies.get(message["parent_header"].get("msg_id"))
        if reply and not reply.done():
            reply.set_result(message["content"])

    def _on_broadcast(self, message: Message) -> None:
        kind = message["msg_type"]
        request = message["parent_header"].get("msg_id")
        handler = self._handlers.get(request)
        if kind == "status":
            if message["content"].get("execution_state") == "idle" and request in self._finished:
                self._finished[request].set()
        elif kind in COMM_MESSAGES:
            if self.on_comm:
                self.on_comm(message)
        elif handler:
            handler(message)
        elif kind in OUTPUT_MESSAGES and self.on_stray_output:
            self.on_stray_output(message)
