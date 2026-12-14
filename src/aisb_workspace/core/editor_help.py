"""Help for the code editor: completion, documentation, definitions and signatures.

The live kernel answers first: it knows the objects that actually exist, such
as a DataFrame's columns. When it cannot (it is running a cell, or the name has
not been run yet), `StaticHelp` answers from the code instead. The kernel is
never made to wait: while it is busy it is not asked at all.
"""

import ast
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from .kernel import Kernel
from .runner import KernelState
from .static_help import Source, StaticHelp

# The code of the cells above a cell (all of them for an unknown cell): what the static answers read.
CellsAbove = Callable[[str | None], Sequence[str]]

_NAME_BEFORE_CURSOR = re.compile(r"[\w.]*$")
_NAME_AFTER_CURSOR = re.compile(r"\w*")


class EditorHelp:
    def __init__(
        self,
        kernel: Kernel,
        state: KernelState,
        static: StaticHelp | None = None,
        cells_above: CellsAbove = lambda cell_id: (),
    ):
        self._kernel = kernel
        self._state = state
        self._static = static
        self._cells_above = cells_above

    def close(self) -> None:
        if self._static:
            self._static.close()

    async def complete(self, code: str, cursor: int, cell_id: str | None = None) -> dict[str, Any]:
        # With only spaces before the cursor on its line there is nothing to complete. Not asking
        # also spares the kernel: IPython 9's completer fails on such a line and prints a
        # traceback to Workspace's terminal.
        if not code[:cursor].rsplit("\n", 1)[-1].strip():
            return {"matches": [], "types": [], "start": cursor, "end": cursor}
        live = await self._live_completions(code, cursor)
        if live["matches"] or self._static is None:
            return live
        return await self._static.complete(self._source(code, cursor, cell_id)) or live

    async def inspect(self, code: str, cursor: int, cell_id: str | None = None) -> dict[str, Any]:
        """The documentation of the object under the cursor."""
        live = await self._live_docs(code, cursor)
        if live["found"] or self._static is None:
            return live
        return await self._static.inspect(self._source(code, cursor, cell_id)) or live

    async def locate(self, code: str, cursor: int, cell_id: str | None = None) -> dict[str, Any]:
        """Where the name under the cursor is defined: {"path", "line"}, or {} if that is not a file.

        This is what lets a participant open the source of a helper or a test
        straight from the code that uses it.
        """
        live = await self._live_location(code, cursor)
        if live or self._static is None:
            return live
        return await self._static.locate(self._source(code, cursor, cell_id)) or {}

    async def signature(self, code: str, cursor: int, cell_id: str | None = None) -> dict[str, Any]:
        """The signatures of the call being typed, with the parameter the cursor is at: {"signatures": [...]}.

        Only the code answers this: the kernel protocol has no request for it.
        """
        if self._static is None:
            return {"signatures": []}
        return await self._static.signature(self._source(code, cursor, cell_id)) or {"signatures": []}

    def _source(self, code: str, cursor: int, cell_id: str | None) -> Source:
        return Source(cells_above=self._cells_above(cell_id), code=code, cursor=cursor)

    # ---- the live kernel's answers ----

    async def _live_completions(self, code: str, cursor: int) -> dict[str, Any]:
        nothing: dict[str, Any] = {"matches": [], "types": [], "start": cursor, "end": cursor}
        if self._state.status != "idle":
            return nothing
        try:
            reply = await self._kernel.complete(code, cursor)
        except TimeoutError:
            return nothing
        types = reply.get("metadata", {}).get("_jupyter_types_experimental", [])
        return {
            "matches": reply.get("matches", []),
            "types": [entry.get("type") for entry in types],
            "start": reply.get("cursor_start"),
            "end": reply.get("cursor_end"),
        }

    async def _live_docs(self, code: str, cursor: int) -> dict[str, Any]:
        if self._state.status != "idle":
            return {"found": False}
        try:
            reply = await self._kernel.inspect(code, cursor)
        except TimeoutError:
            return {"found": False}
        return {"found": reply.get("found", False), "text": reply.get("data", {}).get("text/plain", "")}

    async def _live_location(self, code: str, cursor: int) -> dict[str, Any]:
        name = dotted_name_at(code, cursor)
        if name is None or self._state.status != "idle":
            return {}
        # Look through decorators: a decorated test should open at the test, not at the wrapper.
        inspect = "__import__('inspect')"
        target = f"{inspect}.unwrap({name})"
        try:
            found = await self._kernel.evaluate(
                {
                    "path": f"{inspect}.getsourcefile({target})",
                    "line": f"{inspect}.getsourcelines({target})[1]",
                }
            )
        except TimeoutError:
            return {}
        try:
            path, line = ast.literal_eval(found.get("path") or "None"), int(found.get("line") or 0)
        except (ValueError, SyntaxError):
            return {}
        if not isinstance(path, str) or not Path(path).is_file():
            return {}  # defined in the lab itself, or built in
        return {"path": path, "line": line}


def dotted_name_at(code: str, cursor: int) -> str | None:
    """The identifier, with any `module.` prefix, that the cursor is on."""
    before = _NAME_BEFORE_CURSOR.search(code[:cursor])
    after = _NAME_AFTER_CURSOR.match(code[cursor:])
    assert before is not None and after is not None  # both patterns match the empty string
    name = (before.group(0) + after.group(0)).strip(".")
    is_name = bool(name) and all(part.isidentifier() for part in name.split("."))
    return name if is_name else None
