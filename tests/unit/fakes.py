"""Test doubles shared by the unit tests."""

import asyncio
from collections.abc import Callable
from typing import Any

from aisb_workspace.core.kernel import KernelError, Message, MessageHandler


class FakeClock:
    def __init__(self) -> None:
        self.time = 0.0

    def now(self) -> float:
        return self.time


def _message(msg_type: str, **content: Any) -> Message:
    return {"msg_type": msg_type, "content": content, "parent_header": {}}


class FakeKernel:
    """A kernel that follows one-line scripts instead of running Python.

    Each line of the "code" is a directive:

        print <text>      write <text> to stdout
        show <id> <text>  display <text> under display id <id>
        update <id> <text>  update the display with id <id>
        input <prompt>    ask for input, then print the answer
        wait              block until the test sets `kernel.gate`, or until an interrupt
        catch             like wait, but an interrupt is caught: the cell then ends normally
        redraw            clear the output, but only once the next output arrives
        capture <comm>    an Output widget with comm id <comm> starts capturing this run
        fail              raise an error
    """

    def __init__(self, fail_to_start: bool = False) -> None:
        self.on_comm: MessageHandler | None = None
        self.on_stray_output: MessageHandler | None = None
        self.on_death: Callable[[], None] | None = None
        self.comms_sent: list[tuple[str, dict[str, Any]]] = []
        # What `evaluate` answers, and what it was last asked.
        self.evaluation: dict[str, str | None] = {}
        self.evaluated: dict[str, str] = {}
        self.fail_to_start = fail_to_start
        self.started = 0
        self.running = False  # started and not shut down since
        self.start_gate: asyncio.Event | None = None  # if set, starting waits for it
        self.interrupted = 0
        self.executed: list[str] = []
        self.gate = asyncio.Event()
        self._interrupted = asyncio.Event()
        self._restarted = asyncio.Event()
        self._input: asyncio.Future[str] | None = None
        self._count = 0

    async def start(self) -> None:
        if self.fail_to_start:
            raise KernelError("no ipykernel")
        if self.start_gate is not None:
            await self.start_gate.wait()
        self.started += 1
        self.running = True

    async def shutdown(self) -> None:
        self.running = False

    async def restart(self) -> None:
        self._count = 0
        self._restarted.set()  # whatever is running is abandoned, as with a real kernel
        self._restarted = asyncio.Event()
        await asyncio.sleep(0)  # a real restart takes a while; at least let others run
        await self.start()

    async def interrupt(self) -> None:
        self.interrupted += 1
        self._interrupted.set()

    async def execute(self, code: str, on_message: MessageHandler) -> Message:
        self.executed.append(code)
        self._count += 1
        self._interrupted.clear()
        # Like the real kernel, stamp each message with the request that caused it.
        request = {"msg_id": f"run{self._count}"}

        def emit(message: Message) -> None:
            on_message({**message, "parent_header": request})

        emit(_message("execute_input", execution_count=self._count, code=code))
        for line in code.split("\n"):
            directive, _, argument = line.partition(" ")
            if directive == "print":
                emit(_message("stream", name="stdout", text=argument + "\n"))
            elif directive in ("show", "update"):
                display_id, _, text = argument.partition(" ")
                kind = "display_data" if directive == "show" else "update_display_data"
                emit(_message(kind, data={"text/plain": text}, transient={"display_id": display_id}))
            elif directive == "input":
                self._input = asyncio.get_running_loop().create_future()
                emit(_message("input_request", prompt=argument, password=False))
                emit(_message("stream", name="stdout", text=await self._input + "\n"))
            elif directive == "catch":
                if await self._wait_for_gate() == "restart":
                    return {"status": "aborted"}
            elif directive == "wait":
                stopped = await self._wait_for_gate()
                if stopped == "restart":
                    return {"status": "aborted"}
                if stopped == "interrupt":
                    emit(
                        _message(
                            "error", ename="KeyboardInterrupt", evalue="", traceback=["KeyboardInterrupt"]
                        )
                    )
                    return {"status": "error"}
            elif directive == "redraw":
                emit(_message("clear_output", wait=True))
            elif directive == "capture" and self.on_comm:
                state = {"msg_id": request["msg_id"], "outputs": []}
                self.on_comm(_message("comm_open", comm_id=argument, data={"state": state}))
            elif directive == "fail":
                emit(_message("error", ename="Boom", evalue="failed", traceback=["Boom: failed"]))
                return {"status": "error"}
        return {"status": "ok"}

    async def _wait_for_gate(self) -> str:
        """Block until the test opens the gate ("gate"), or an interrupt or a restart ends the wait."""
        waits = {
            asyncio.ensure_future(self.gate.wait()): "gate",
            asyncio.ensure_future(self._interrupted.wait()): "interrupt",
            asyncio.ensure_future(self._restarted.wait()): "restart",
        }
        done, pending = await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
        for wait in pending:
            wait.cancel()
        return waits[next(iter(done))]

    def send_input(self, value: str) -> None:
        assert self._input is not None
        self._input.set_result(value)

    async def evaluate(self, expressions: dict[str, str]) -> dict[str, str | None]:
        self.evaluated = expressions
        return dict(self.evaluation)

    def send_comm(self, msg_type: str, content: dict[str, Any], buffers: list[bytes]) -> None:
        self.comms_sent.append((msg_type, content))

    async def complete(self, code: str, cursor: int) -> Message:
        return {"matches": ["print"], "cursor_start": 0, "cursor_end": cursor, "metadata": {}}

    async def inspect(self, code: str, cursor: int) -> Message:
        return {"found": True, "data": {"text/plain": "docs"}}
