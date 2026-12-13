"""Help for the code editor that only the live kernel can give.

Completion, documentation and "where is this defined" are answered from the
objects that actually exist in the participant's kernel. They are extras: when
the kernel is busy running a cell they answer "nothing" at once instead of
making the editor wait.
"""

import ast
import re
from pathlib import Path
from typing import Any

from .kernel import Kernel
from .runner import KernelState

_NAME_BEFORE_CURSOR = re.compile(r"[\w.]*$")
_NAME_AFTER_CURSOR = re.compile(r"\w*")


class EditorHelp:
    def __init__(self, kernel: Kernel, state: KernelState):
        self._kernel = kernel
        self._state = state

    async def complete(self, code: str, cursor: int) -> dict[str, Any]:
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

    async def inspect(self, code: str, cursor: int) -> dict[str, Any]:
        """The documentation of the object under the cursor."""
        if self._state.status != "idle":
            return {"found": False}
        try:
            reply = await self._kernel.inspect(code, cursor)
        except TimeoutError:
            return {"found": False}
        return {"found": reply.get("found", False), "text": reply.get("data", {}).get("text/plain", "")}

    async def locate(self, code: str, cursor: int) -> dict[str, Any]:
        """Where the name under the cursor is defined: {"path", "line"}, or {} if that is not a file.

        This is what lets a participant open the source of a helper or a test
        straight from the code that uses it.
        """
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
