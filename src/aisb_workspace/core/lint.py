"""Static checks shown in the editor as the participant types."""

import asyncio
import json
import sys
from collections.abc import Sequence
from typing import Any

from .document import Cell

# One finding: zero-based positions within the cell, a message, and a severity.
Diagnostic = dict[str, Any]
Diagnostics = dict[str, list[Diagnostic]]

# Syntax errors and pyflakes checks, minus those that fire all the time in
# cell-by-cell code (unused imports, redefinitions, imports not at the top).
_SELECT = "E9,F"
_IGNORE = "F401,F811,F841,E402"
# Findings that will fail at run time, as opposed to style.
_ERROR_CODES = ("invalid-syntax", "E9", "F82")


async def lint(cells: Sequence[Cell]) -> Diagnostics:
    """Run ruff over all code cells as one file and map its findings back to cells.

    Checking the cells together lets ruff see names defined in earlier cells,
    which is what makes "undefined name" meaningful in a notebook.
    """
    lines: list[str] = []
    owners: list[tuple[str, int]] = []  # file line -> (cell id, line within the cell)
    for cell in cells:
        if cell.cell_type != "code":
            continue
        for number, line in enumerate(cell.source.split("\n")):
            # IPython magics and shell escapes are not Python.
            lines.append("pass" if line.lstrip().startswith(("%", "!")) else line)
            owners.append((cell.id, number))
        lines.append("")
        owners.append((cell.id, -1))

    findings = await _run_ruff("\n".join(lines))
    diagnostics: Diagnostics = {}
    for finding in findings:
        start, end = finding["location"], finding["end_location"]
        if not 1 <= start["row"] <= len(owners):
            continue
        cell_id, line = owners[start["row"] - 1]
        end_cell, end_line = owners[min(end["row"], len(owners)) - 1]
        if line < 0:
            continue
        end_column = end["column"] - 1
        if end_cell != cell_id or end_line < 0:
            # The finding runs past the cell; mark to the end of its first line.
            end_line, end_column = line, len(lines[start["row"] - 1])
        code = finding.get("code") or "invalid-syntax"
        diagnostics.setdefault(cell_id, []).append(
            {
                "line": line,
                "column": start["column"] - 1,
                "end_line": end_line,
                "end_column": end_column,
                "message": finding["message"],
                "code": code,
                "severity": "error" if code.startswith(_ERROR_CODES) else "warning",
            }
        )
    return diagnostics


async def _run_ruff(source: str) -> list[dict[str, Any]]:
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "ruff", "check", "--isolated", "--quiet", "--output-format", "json",
        "--select", _SELECT, "--ignore", _IGNORE, "--stdin-filename", "lab.py", "-",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
    )  # fmt: skip
    stdout, _ = await process.communicate(source.encode())
    try:
        findings = json.loads(stdout or b"[]")
    except json.JSONDecodeError:
        return []
    return findings if isinstance(findings, list) else []
