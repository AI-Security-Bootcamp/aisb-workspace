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
    return {"msg_type": msg_type, "content": content}


class FakeKernel:
    """A kernel that follows one-line scripts instead of running Python.

    Each line of the "code" is a directive:

        print <text>      write <text> to stdout
        show <id> <text>  display <text> under display id <id>
        update <id> <text>  update the display with id <id>
        input <prompt>    ask for input, then print the answer
        wait              block until the test sets `kernel.gate`
        fail              raise an error
    """

    def __init__(self, fail_to_start: bool = False) -> None:
        self.fail_to_start = fail_to_start
        self.started = 0
        self.interrupted = 0
        self.executed: list[str] = []
        self.gate = asyncio.Event()
        self._turn = asyncio.Lock()
        self._input: asyncio.Future[str] | None = None
        self._count = 0

    async def start(self) -> None:
        if self.fail_to_start:
            raise KernelError("no ipykernel")
        self.started += 1

    async def shutdown(self) -> None:
        pass

    async def restart(self) -> None:
        self._count = 0
        await self.start()

    async def interrupt(self) -> None:
        self.interrupted += 1

    async def execute(self, code: str, on_message: MessageHandler, on_start: Callable[[], None]) -> Message:
        async with self._turn:
            on_start()
            self.executed.append(code)
            self._count += 1
            on_message(_message("execute_input", execution_count=self._count, code=code))
            for line in code.split("\n"):
                directive, _, argument = line.partition(" ")
                if directive == "print":
                    on_message(_message("stream", name="stdout", text=argument + "\n"))
                elif directive in ("show", "update"):
                    display_id, _, text = argument.partition(" ")
                    kind = "display_data" if directive == "show" else "update_display_data"
                    on_message(
                        _message(kind, data={"text/plain": text}, transient={"display_id": display_id})
                    )
                elif directive == "input":
                    self._input = asyncio.get_running_loop().create_future()
                    on_message(_message("input_request", prompt=argument, password=False))
                    on_message(_message("stream", name="stdout", text=await self._input + "\n"))
                elif directive == "wait":
                    await self.gate.wait()
                elif directive == "fail":
                    on_message(_message("error", ename="Boom", evalue="failed", traceback=["Boom: failed"]))
                    return {"status": "error"}
            return {"status": "ok"}

    def send_input(self, value: str) -> None:
        assert self._input is not None
        self._input.set_result(value)

    async def complete(self, code: str, cursor: int) -> Message:
        return {"matches": ["print"], "cursor_start": 0, "cursor_end": cursor, "metadata": {}}

    async def inspect(self, code: str, cursor: int, detail_level: int = 0) -> Message:
        return {"found": True, "data": {"text/plain": "docs"}}
