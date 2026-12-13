"""Editor help from reading the code, for when the kernel cannot answer.

The kernel answers completion, documentation and "where is this defined" from
live objects, which is the best answer there is. But it answers only when it is
idle, and only about names that have been run. A Day 2 evaluation keeps it busy
for minutes, and a cell that has not been run yet defines nothing.

`StaticHelp` answers from the code instead, with jedi (the library IPython
itself completes with). It reads the cells above the one being edited and the
packages of the lab's own Python environment, so it knows what the lab imports
even before the import has run. It also gives signature help (the parameters
of the call being typed), which the kernel protocol has no request for.

jedi is not thread-safe and its first look at a large package can take
seconds, so calls run one at a time in a worker thread, each with a time limit.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import jedi

from ..labfile.magics import without_magics

log = logging.getLogger(__name__)

# A completion that is still being computed after this long is no use to the participant.
TIME_LIMIT = 5.0
MAX_COMPLETIONS = 200
# Where jedi keeps its copy of the standard library's type stubs: not a file to show.
_JEDI_FILES = Path(jedi.__file__).parent
Result = TypeVar("Result")


@dataclass(frozen=True)
class Source:
    """The code being edited, with the cells above it that jedi needs to make sense of it."""

    cells_above: Sequence[str]
    code: str
    # A character offset into `code`, as the kernel counts them.
    cursor: int


class StaticHelp:
    def __init__(self, python: str, lab_path: Path, repository_root: Path):
        self._python = python
        # A path for the lab's code as jedi sees it: answers about it are "in the lab itself".
        self._lab_path = lab_path
        # The lab imports from its own folder and (after adding it to sys.path) the repository root.
        self._project = jedi.Project(
            path=repository_root, added_sys_path=[str(lab_path.parent), str(repository_root)]
        )
        self._environment: Any = None
        self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="static-help")

    def close(self) -> None:
        self._worker.shutdown(wait=False, cancel_futures=True)

    # ---- the questions ----

    async def complete(self, source: Source) -> dict[str, Any] | None:
        """Completions at the cursor, in the kernel's reply shape; None if there are none."""

        def complete(script: jedi.Script, line: int, column: int) -> dict[str, Any] | None:
            completions = script.complete(line, column)
            if not completions:
                return None
            typed = len(completions[0].name_with_symbols) - len(completions[0].complete or "")
            # Private names only once the participant starts one, as IPython does.
            if not source.code[source.cursor - typed : source.cursor].startswith("_"):
                completions = [c for c in completions if not c.name.startswith("_")] or completions
            completions = completions[:MAX_COMPLETIONS]
            return {
                "matches": [c.name_with_symbols for c in completions],
                "types": [c.type for c in completions],
                "start": source.cursor - typed,
                "end": source.cursor,
            }

        return await self._ask(source, complete)

    async def inspect(self, source: Source) -> dict[str, Any] | None:
        """The documentation of the name at the cursor, as the kernel's `inspect` has it; None if unknown."""

        def inspect(script: jedi.Script, line: int, column: int) -> dict[str, Any] | None:
            for name in script.help(line, column):
                signatures = [signature.to_string() for signature in name.get_signatures()]
                docstring = name.docstring(raw=True).strip()
                if not (signatures or docstring):
                    continue
                parts = [f"Signature: {signature}" for signature in signatures]
                parts.append(f"Type:      {name.type}")
                if docstring:
                    parts.append(f"Docstring:\n{docstring}")
                return {"found": True, "text": "\n".join(parts)}
            return None

        return await self._ask(source, inspect)

    async def locate(self, source: Source) -> dict[str, Any] | None:
        """Where the name at the cursor is defined, as {"path", "line"}; None if not in a file."""

        def locate(script: jedi.Script, line: int, column: int) -> dict[str, Any] | None:
            for name in script.goto(line, column, follow_imports=True):
                path = name.module_path
                if path is None or name.line is None or path == self._lab_path:
                    continue  # built in, or defined in the lab itself
                if path.is_relative_to(_JEDI_FILES) or not path.is_file():
                    continue  # a type stub jedi ships, not the code that runs
                return {"path": str(path), "line": name.line}
            return None

        return await self._ask(source, locate)

    async def signature(self, source: Source) -> dict[str, Any] | None:
        """The signatures of the call the cursor is in, and which parameter it is at; None outside a call."""

        def signature(script: jedi.Script, line: int, column: int) -> dict[str, Any] | None:
            signatures = script.get_signatures(line, column)
            if not signatures:
                return None
            return {
                "signatures": [
                    {
                        "label": s.to_string(),
                        "params": [p.to_string() for p in s.params],
                        # None when the cursor is past the last parameter (an extra argument).
                        "active": s.index,
                        "doc": _first_paragraph(s.docstring(raw=True)),
                    }
                    for s in signatures
                ]
            }

        return await self._ask(source, signature)

    # ---- running jedi ----

    async def _ask(
        self, source: Source, question: Callable[[jedi.Script, int, int], Result]
    ) -> Result | None:
        position = _position(source)
        if position is None:
            return None
        text, line, column = position

        def answer() -> Result | None:
            try:
                script = jedi.Script(
                    text, path=self._lab_path, project=self._project, environment=self._env()
                )
                return question(script, line, column)
            except Exception:
                # jedi is an extra: a failure in it must never get in the participant's way.
                log.debug("Static analysis failed", exc_info=True)
                return None

        loop = asyncio.get_running_loop()
        try:
            return await asyncio.wait_for(loop.run_in_executor(self._worker, answer), TIME_LIMIT)
        except (TimeoutError, RuntimeError):  # RuntimeError: the worker was shut down
            return None

    def _env(self) -> Any:
        """The lab's Python environment as jedi reads it. Created on first use: it starts a process."""
        if self._environment is None:
            self._environment = jedi.create_environment(self._python, safe=False)
        return self._environment


def _position(source: Source) -> tuple[str, int, int] | None:
    """The text jedi reads and the cursor's line (from 1) and column in it; None on a magic line.

    Magic and shell lines (`%pip`, `!ls`) are not Python: they become `pass`,
    line for line, so the cursor's line number stays right.
    """
    above = "".join(without_magics(cell) + "\n\n" for cell in source.cells_above)
    code_lines = source.code[: source.cursor].split("\n")
    cursor_line = source.code.split("\n")[len(code_lines) - 1]
    if cursor_line.lstrip().startswith(("%", "!")):
        return None
    line = above.count("\n") + len(code_lines)
    return above + without_magics(source.code), line, len(code_lines[-1])


def _first_paragraph(docstring: str) -> str:
    return docstring.strip().split("\n\n")[0].strip()
