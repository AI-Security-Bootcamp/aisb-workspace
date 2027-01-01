"""What Workspace records for the bootcamp's instructors: an event log on this machine.

Instructors want to know where participants get stuck and where the labs need
work: how long each exercise takes, which tests fail and why, when people
reach for the solution, what they ask the assistant, and what breaks. Workspace
appends one JSON line per event to `~/.local/state/aisb-workspace/events.jsonl`
(under `$XDG_STATE_HOME` if set). Nothing is sent anywhere: the instructors'
script (`instructor_setup/telemetry.py` in the bootcamp repository) copies the
file over SSH.

Recording is on by default; `telemetry = false` in the config file turns it
off (see config.py).

Every event carries `v` (the schema version), `ts` (UTC, ISO 8601), `type`,
`host`, `user` and `repo` (which machine, account and checkout: pairs sharing
an account each have their own checkout), and `pid` (which Workspace process).
Events about the open lab add `lab` (its path in the repository) and, for a
cell, `cell` and `exercise` (the number of the exercise it belongs to, such as
"2.2.1"). docs/TELEMETRY.md lists the event types.

Not recorded: code, outputs, terminal contents, file contents, the assistant's
answers. The participant's prompts to the assistant are recorded.
"""

import fcntl
import getpass
import json
import logging
import os
import re
import socket
import subprocess
import time
import traceback
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .document import Notebook, UnknownCell
from .session import LabSession

log = logging.getLogger(__name__)

SCHEMA_VERSION = 1
LOG_NAME = "events.jsonl"
# A full log is moved aside (events-<time>.jsonl) and a new one started.
MAX_LOG_BYTES = 50 * 1024 * 1024
# Longest text kept: a prompt, and a message (an error, an assertion).
PROMPT_LIMIT = 20_000
MESSAGE_LIMIT = 300
TRACEBACK_LIMIT = 4_000
# Edits to one cell are recorded at most this often, in seconds: enough to see when someone worked.
EDIT_INTERVAL = 60

# "### Exercise 2.2.1: Write a monitor", "## Exercise 0.4 (Optional): …": the exercise number.
_EXERCISE_HEADING = re.compile(r"^#{1,6}\s+Exercise\s+(\d+(?:\.\d+)*[a-z]?)\b", re.MULTILINE)
# What aisb_utils' @report prints for each test: "__main__.test_monitor passed." (coloured).
_TEST_RESULT = re.compile(r"(?:^|[\s.])(test_\w+) (passed|failed)\.", re.MULTILINE)
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_MISSING_MODULE = re.compile(r"No module named '([^']+)'")
# How a tool call that Claude Code's auto mode refused reads.
_AUTO_MODE_DENIAL = "denied by the Claude Code auto mode classifier"


def state_directory() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "aisb-workspace"


class EventLog:
    """An append-only JSON Lines file. Several Workspace processes may write to it at once."""

    def __init__(self, path: Path, repo: Path, max_bytes: int = MAX_LOG_BYTES, instance: str = ""):
        self.path = path
        self._max_bytes = max_bytes
        self._context = {
            "host": socket.gethostname(),
            "user": getpass.getuser(),
            "repo": str(repo),
            # Which of the checkout's Workspaces ("" for the default one; see core/instance.py).
            "instance": instance,
            "pid": os.getpid(),
        }

    def write(self, type: str, **fields: Any) -> None:
        event = {"v": SCHEMA_VERSION, "ts": _now(), "type": type, **self._context, **fields}
        line = json.dumps(event, ensure_ascii=False, default=str) + "\n"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf-8") as file:
                # The lock keeps lines whole and lets one process at a time move a full log aside.
                fcntl.flock(file, fcntl.LOCK_EX)
                size = file.tell()
                # A full log is moved aside; an empty one never is, whatever the line's size.
                if size > 0 and size + len(line) > self._max_bytes and self.path.exists():
                    self.path.rename(self._aside_path())
                    with open(self.path, "a", encoding="utf-8") as fresh:
                        fresh.write(line)
                else:
                    file.write(line)
        except OSError as error:  # telemetry must never get in the participant's way
            log.warning("Could not record %s in %s: %s", type, self.path, error)

    def _aside_path(self) -> Path:
        """A new name for a full log: never one already taken, or that log would be overwritten."""
        stamp = time.strftime("%Y%m%dT%H%M%S")
        aside, number = self.path.with_name(f"events-{stamp}.jsonl"), 0
        while aside.exists():  # moved aside within the same second already
            number += 1
            aside = self.path.with_name(f"events-{stamp}-{number}.jsonl")
        return aside


class NoLog(EventLog):
    """Recording turned off: every event is dropped."""

    def __init__(self) -> None:
        pass

    def write(self, type: str, **fields: Any) -> None:
        pass


class LabTelemetry:
    """Records what happens in one open lab, from the events its session sends to the browser.

    Subscribed to the session like a browser tab (see `LabSession.subscribe`).
    """

    def __init__(self, events: EventLog, session: LabSession, lab: str, file: str | None = None):
        self._events = events
        self._session = session
        # The handed-out lab, the same for everyone working on it, and the file their work is in.
        self._lab = lab
        self._file = file or lab
        self._last_edit: dict[str, float] = {}
        self._chat_seen: set[str] = set()
        # Cells seen running: only their next idle event is a finished run.
        self._running: set[str] = set()
        # The assistant's tool calls since its last turn ended, summed up when it ends.
        self._tools: Counter[str] = Counter()
        self._tool_errors = 0
        self._denials = 0
        self._views_opened: set[str] = set()
        self._kernel_status = ""
        self._save_problem = ""
        # The version of the lab the participant is being told about; "" for none.
        self._offered_update = ""

    def record(self, type: str, cell: str | None = None, **fields: Any) -> None:
        """Record an event of this lab; `cell` adds the cell and its exercise."""
        if cell is not None:
            fields = {"cell": cell, "exercise": exercise_of(self._session.notebook, cell), **fields}
        self._events.write(type, lab=self._lab, file=self._file, **fields)

    def view_opened(self, name: str, kind: str) -> None:
        """Record that a view was opened: once, however often it is loaded."""
        if name not in self._views_opened:
            self._views_opened.add(name)
            self.record("view_opened", kind=kind)

    def __call__(self, event: dict[str, Any]) -> None:
        try:
            self._follow(event)
        except Exception:  # a bug here must not break the session's broadcasting
            log.exception("Recording %s failed", event.get("type"))

    def _follow(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "cell_source":
            self._edited(event["id"], event.get("actor", "participant"))
        elif kind == "cell_run":
            self._run_state(event)
        elif kind == "kernel":
            self._kernel(event.get("status", ""), event.get("message", ""))
        elif kind == "save_failed" and event.get("message") != self._save_problem:
            self._save_problem = event.get("message", "")
            self.record("save_failed", message=_short(self._save_problem))
        elif kind == "saved":
            self._save_problem = ""
        elif kind == "chat_item":
            self._chat(event["item"])
        elif kind == "lab_update":
            self._lab_update(event["lab_update"])

    def _edited(self, cell: str, actor: str) -> None:
        now = time.monotonic()
        if now - self._last_edit.get(cell, -EDIT_INTERVAL) >= EDIT_INTERVAL:
            self._last_edit[cell] = now
            self.record("cell_edited", cell, by=actor)

    def _run_state(self, event: dict[str, Any]) -> None:
        """Record a run when it finishes: the cell went from running to idle.

        A queued run that is cancelled also goes back to idle, still showing how the
        cell's last run went; that is not a new run.
        """
        cell_id, status = event["id"], event.get("status")
        if status == "running":
            self._running.add(cell_id)
        elif status == "idle" and cell_id in self._running:
            self._running.discard(cell_id)
            if event.get("run_ok") is not None:
                self._ran(event)

    def _ran(self, event: dict[str, Any]) -> None:
        cell_id = event["id"]
        try:
            outputs = self._session.notebook.get(cell_id).outputs
        except UnknownCell:  # deleted while it ran
            outputs = []
        started = event.get("run_started_at")  # seconds since the epoch
        duration = round(max(time.time() - started, 0.0), 2) if started else None
        self.record(
            "cell_run",
            cell_id,
            ok=bool(event["run_ok"]),
            by=event.get("run_by") or "participant",
            duration_s=duration,
            tests=reported_tests(outputs),
            error=error_of(outputs),
        )

    def _kernel(self, status: str, message: str) -> None:
        if status == self._kernel_status:
            return
        previous, self._kernel_status = self._kernel_status, status
        if status == "failed":
            self.record("kernel_failed", message=_short(message))
        elif status == "restarting" or (status == "starting" and previous not in ("", "starting")):
            self.record("kernel_restarted")

    def _lab_update(self, update: dict[str, Any] | None) -> None:
        """Record that an update of the lab was offered, and what became of the offer."""
        offered, self._offered_update = self._offered_update, update["version"] if update else ""
        if self._offered_update and self._offered_update != offered:
            self.record("lab_update_offered", version=self._offered_update)
        elif offered and not self._offered_update:
            merged = self._session.notebook.settings.copied_version == offered
            self.record("lab_update_merged" if merged else "lab_update_dismissed", version=offered)

    def _chat(self, item: dict[str, Any]) -> None:
        kind, item_id = item.get("kind"), str(item.get("id"))
        if kind == "tool":
            # A tool item is sent again as it progresses; it counts once it has finished.
            if item.get("status") in ("running", None) or item_id in self._chat_seen:
                return
            self._chat_seen.add(item_id)
            self._tools[str(item.get("name"))] += 1
            if item.get("status") == "error":
                self._tool_errors += 1
                if _AUTO_MODE_DENIAL in str(item.get("result") or ""):
                    self._denials += 1
            return
        if item_id in self._chat_seen or kind not in ("user", "error", "turn_end"):
            return
        self._chat_seen.add(item_id)
        if kind == "user":
            focused = item.get("cell")
            self.record("assistant_prompt", focused, text=_short(str(item.get("text", "")), PROMPT_LIMIT))
        elif kind == "error":
            self.record("assistant_error", message=_short(str(item.get("text", ""))))
        else:
            self.record(
                "assistant_turn",
                duration_s=round((item.get("duration_ms") or 0) / 1000, 1),
                cost_usd=item.get("cost_usd"),
                interrupted=bool(item.get("interrupted")),
                tools=dict(self._tools),
                tool_errors=self._tool_errors,
                denials=self._denials,
            )
            self._tools, self._tool_errors, self._denials = Counter(), 0, 0


class ErrorRecorder(logging.Handler):
    """Records Workspace's own errors (whatever it logs at ERROR), with their tracebacks."""

    def __init__(self, events: EventLog):
        super().__init__(level=logging.ERROR)
        self._events = events

    def emit(self, record: logging.LogRecord) -> None:
        error = record.exc_info[1] if record.exc_info else None
        trace = "".join(traceback.format_exception(error)) if error else ""
        self._events.write(
            "workspace_error",
            logger=record.name,
            message=_short(record.getMessage()),
            error_type=type(error).__name__ if error else None,
            traceback=trace[-TRACEBACK_LIMIT:],
        )


# ---- reading a lab ----


def exercise_of(notebook: Notebook, cell_id: str) -> str | None:
    """The number of the exercise a cell belongs to: the last "Exercise N" heading at or above it."""
    exercise = None
    for cell in notebook.cells:
        if cell.cell_type == "markdown":
            for number in _EXERCISE_HEADING.findall(cell.source):
                exercise = number
        if cell.id == cell_id:
            return exercise
    return None


def reported_tests(outputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The tests a run reported, from what aisb_utils' @report prints: name and whether it passed.

    A failing test also raises, so the run's error belongs to the last failed test.
    """
    printed = _ANSI.sub(
        "", "".join(str(o.get("text", "")) for o in outputs if o.get("output_type") == "stream")
    )
    results = [
        {"name": name, "passed": outcome == "passed"} for name, outcome in _TEST_RESULT.findall(printed)
    ]
    error = error_of(outputs)
    failed = [result for result in results if not result["passed"]]
    if error and failed and error.get("message"):
        failed[-1]["message"] = error["message"]
    return results


def error_of(outputs: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The error a run ended with: its type, and for a few types the detail worth counting.

    Other messages can hold anything (paths, keys in an API error), so they are left out.
    """
    for output in outputs:
        if output.get("output_type") != "error":
            continue
        name, value = str(output.get("ename", "")), _ANSI.sub("", str(output.get("evalue", "")))
        error: dict[str, Any] = {"type": name}
        if missing := _MISSING_MODULE.search(value):
            error["module"] = missing.group(1)
        elif name == "AssertionError" and value:
            error["message"] = _short(value.splitlines()[0])
        return error
    return None


def repository_commit(root: Path) -> str | None:
    """The commit the repository is at, so an exercise's numbers can be matched to its text."""
    try:
        found = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return found.stdout.strip() or None if found.returncode == 0 else None


def _short(text: str, limit: int = MESSAGE_LIMIT) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
