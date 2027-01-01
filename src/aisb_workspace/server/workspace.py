"""The labs one Workspace server can open, and the one that is open.

A participant works on one lab at a time, but moves between labs during a day.
`Workspace` holds the open lab (its session, assistant and operations) and the
browser tabs connected to it. Opening another lab saves and closes the current
one, then sends every tab the new lab.

Only labs inside `root` can be opened: the repository Workspace was started in
(see `core.files.repository_root`). The browser names a lab by its path, so that path is
checked to stay inside `root`, following symlinks.
"""

import asyncio
import importlib.metadata
import logging
import os
import re
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from starlette.responses import PlainTextResponse
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send
from starlette.types import Message as ASGIMessage

from ..assistant.agent import Assistant
from ..core.answers import (
    ANSWERS_SUFFIX,
    LAB_SUFFIX,
    NotWorkspaceAnswers,
    answers_path,
    handed_out_lab,
    is_handed_out,
    prepare_work_file,
    settings_of,
    work_file,
)
from ..core.files import STATE_FOLDER
from ..core.instance import DEFAULT, name_for
from ..core.ports import Ports, as_event
from ..core.servers import Servers
from ..core.session import LabSession
from ..core.telemetry import EventLog, LabTelemetry, NoLog, repository_commit
from ..core.terminal import Terminal, TerminalUnavailable
from ..labfile import LabFileError
from .operations import (
    Message,
    Operation,
    OperationError,
    Reply,
    assistant_operations,
    field,
    session_operations,
)
from .presence import Presence

log = logging.getLogger(__name__)

# Folders never searched for labs: environments, caches and Workspace's own state.
_SKIPPED_FOLDERS = {"node_modules", "__pycache__", "venv", "site-packages"}


@dataclass
class OpenLab:
    session: LabSession
    assistant: Assistant | None
    # Records what happens in the lab for the instructors (see core/telemetry.py).
    telemetry: LabTelemetry | None = None
    # Follows changes other programs make to the lab file, while the lab is open.
    following: "asyncio.Task[Any] | None" = None


# Prepares a lab for the server; raises LabFileError if the file is not a valid lab.
LabOpener = Callable[[Path], OpenLab]
# Another running instance of the checkout with this lab (a path in the checkout) open, as
# (its name, its port); None if none has.
OpenElsewhere = Callable[[str], tuple[str, int] | None]
# Where a tab's events go.
Outbox = Callable[[dict[str, Any]], None]


class Workspace:
    def __init__(
        self,
        root: Path,
        open_lab: LabOpener,
        initial: OpenLab | None = None,
        terminal: Terminal | None = None,
        servers: Servers | None = None,
        port: int | None = None,
        events: EventLog | None = None,
        instance: str = DEFAULT,
        open_elsewhere: OpenElsewhere = lambda lab: None,
        authoring: bool = False,
    ):
        self.root = root.resolve()
        # Which of the checkout's Workspaces this is (see core/instance.py).
        self.instance = instance
        # A lab file is open in one instance at a time: two would each take the other's saves
        # for changes made outside Workspace.
        self._open_elsewhere = open_elsewhere
        # Content authors open the handed-out labs themselves, not a participant's copy.
        self._authoring = authoring
        # The interface this server has, by its script's name ("" if it is not built; see app.py).
        self.interface = ""
        self._started_at = datetime.now(UTC).isoformat(timespec="seconds")
        self._port = port
        # The event log for the instructors; NoLog when recording is off (see core/telemetry.py).
        self.events = events or NoLog()
        self._open_lab = open_lab
        self.lab = initial
        self._tabs: dict[str, Outbox] = {}
        self.presence = Presence()
        # The participant's terminal: one tmux session for this instance (see core/terminal.py).
        self.terminal = terminal or Terminal(self.root, instance)
        # The servers the assistant started for its views (see core/servers.py).
        self.servers = servers or Servers(self.root, instance)
        # Servers on this machine the browser opens through Workspace (see core/ports.py, proxy.py).
        # Each instance keeps its own list; the default one the file Workspace always used.
        self.ports = Ports(
            self.root / STATE_FOLDER / (f"ports-{instance}.json" if instance else "ports.json"),
            processes=lambda: {**dict.fromkeys(self.terminal.processes()), **self.servers.processes()},
            on_change=self._broadcast_ports,
            skip=[port] if port else [],
        )
        self.servers.on_started = self.ports.look_now
        self._background: set[asyncio.Task[Any]] = set()
        self._switching = asyncio.Lock()
        self.operations: dict[str, Operation] = {}
        self._files_app: ASGIApp = _no_files
        self._adopt()

    # ---- lifecycle ----

    def start(self) -> None:
        """Follow the listening ports, and start the open lab. Called once the server runs."""
        self.events.write("workspace_started", version=_version(), port=self._port)
        self.spawn(self.ports.follow())
        self._start_lab()

    def _start_lab(self) -> None:
        """Start the open lab's kernel, and follow its file."""
        if self.lab and self.lab.telemetry:
            self.lab.telemetry.record("lab_opened", commit=repository_commit(self.root))
        if self.lab:
            self.spawn(self.lab.session.start())
            self.lab.following = self.spawn(self.lab.session.follow_lab_file())

    async def close(self) -> None:
        if self.lab:
            await _close(self.lab)
        self.events.write("workspace_stopped")
        for task in list(self._background):
            task.cancel()

    def spawn(self, work: Coroutine[Any, Any, Any]) -> "asyncio.Task[Any]":
        """Run long work (a cell run, a kernel restart) without holding up the connection."""
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(_log_failure)
        task.add_done_callback(self._background.discard)
        return task

    # ---- tabs ----

    def attach(self, tab: str, outbox: Outbox) -> None:
        """Connect a browser tab: it is sent the open lab, then the lab's events."""
        self._tabs[tab] = outbox
        if self.lab:
            self.lab.session.subscribe(outbox)
        outbox(self._first_event(tab))
        outbox(as_event(self.ports.forwards))
        self.presence.join(tab)
        self._broadcast_presence()
        self.events.write("tabs", count=len(self._tabs))

    def detach(self, tab: str) -> None:
        outbox = self._tabs.pop(tab, None)
        if outbox and self.lab:
            self.lab.session.unsubscribe(outbox)
        self.presence.leave(tab)
        self._broadcast_presence()
        self.events.write("tabs", count=len(self._tabs))

    def _broadcast_presence(self) -> None:
        event = self.presence.event()
        for outbox in self._tabs.values():
            outbox(event)

    def _broadcast_ports(self) -> None:
        event = as_event(self.ports.forwards)
        for outbox in self._tabs.values():
            outbox(event)

    def _first_event(self, tab: str) -> dict[str, Any]:
        if self.lab is None:
            return {"type": "no_lab", "tab": tab, "instance": self.label()}
        # `assistant` is null when Workspace runs without one.
        assistant = self.lab.assistant.snapshot() if self.lab.assistant else None
        snapshot = self.lab.session.snapshot()
        return {"type": "init", "tab": tab, **snapshot, "assistant": assistant, "instance": self.label()}

    def label(self) -> dict[str, str]:
        """Which Workspace this is, for the page to show: someone who reached the wrong one
        (through an old port forward, say) sees it at a glance."""
        home = Path.home().resolve()
        checkout = f"~/{self.root.relative_to(home)}" if self.root.is_relative_to(home) else str(self.root)
        return {"checkout": checkout, "name": self.instance, "interface": self.interface}

    def identity(self) -> dict[str, Any]:
        """What this instance says it is when asked at its port (see core/registry.py)."""
        return {
            "checkout": str(self.root),
            "name": self.instance,
            "pid": os.getpid(),
            "version": _version(),
            "lab": self._relative(self.lab) if self.lab else None,
            "started_at": self._started_at,
            "tabs": len(self._tabs),
        }

    # ---- labs ----

    def labs(self) -> list[dict[str, Any]]:
        """Every lab under the root, sorted by path, each followed by the personal copies of it.

        `path` is what to open, `opens` the file the work is in (see core/answers.py), which does
        not exist before the lab is first opened. Both are relative to the root.
        """
        found: list[Path] = []
        for folder, subfolders, names in os.walk(self.root):
            # Pruned in place, so os.walk does not descend. Symlinked folders are not followed.
            subfolders[:] = [s for s in subfolders if not s.startswith(".") and s not in _SKIPPED_FOLDERS]
            found += [Path(folder, name) for name in names if name.endswith((LAB_SUFFIX, ANSWERS_SUFFIX))]
        # A symlinked lab is listed only if it leads to a file inside the root: only those open.
        found = sorted(path for path in found if path.resolve().is_relative_to(self.root))
        labs = [path for path in found if is_handed_out(path)]
        # The answers files of each lab. Files that only have such a name are not Workspace's.
        answers: dict[Path, list[Path]] = {lab: [] for lab in labs}
        for path in found:
            settings = None if is_handed_out(path) else settings_of(path)
            if settings and (lab := handed_out_lab(path, settings)):
                # Also for a lab that is gone (on this git branch, say): the work still opens.
                answers.setdefault(lab, []).append(path)
        entries = []
        for lab, copies in sorted(answers.items()):
            main = lab if lab in labs else answers_path(lab)
            if main == lab or main in copies:
                entries.append(self._lab_entry(main, copy=False))
            entries += [self._lab_entry(path, copy=True) for path in copies if path != answers_path(lab)]
        return entries

    def _lab_entry(self, path: Path, copy: bool) -> dict[str, Any]:
        settings = settings_of(path)
        return {
            "path": path.relative_to(self.root).as_posix(),
            "title": settings.title if settings else None,
            "opens": work_file(path, self._authoring).relative_to(self.root).as_posix(),
            "copy": copy,
        }

    def lab_path(self, path: str) -> Path:
        """The lab a browser names, refused unless it is a lab file inside the root."""
        resolved = (self.root / path).resolve()
        if not (
            resolved.is_relative_to(self.root)
            and resolved.name.endswith((LAB_SUFFIX, ANSWERS_SUFFIX))
            and resolved.is_file()
        ):
            raise OperationError("lab_not_found", f"There is no lab {path!r} in {self.root}.")
        return resolved

    async def open(self, path: Path) -> None:
        """Close the open lab and open `path` instead; every tab is sent the new lab.

        For a handed-out lab, the participant's copy of it opens (see core/answers.py).
        """
        async with self._switching:
            if self.lab and self.lab.session.files.lab_path == work_file(path, self._authoring):
                return
            try:
                new = self._open_lab(prepare_work_file(path, self._authoring))
            except NotWorkspaceAnswers as error:
                raise OperationError("not_workspace_answers", str(error)) from error
            except LabFileError as error:
                raise OperationError(
                    "invalid_lab", f"{path.name} is not a valid lab file: {error}"
                ) from error

            # The tabs and operations move first: closing the old lab can take seconds.
            old, self.lab = self.lab, new
            self._adopt()
            if old and old.telemetry:
                old.session.unsubscribe(old.telemetry)
            for tab, outbox in self._tabs.items():
                if old:
                    old.session.unsubscribe(outbox)
                new.session.subscribe(outbox)
                outbox(self._first_event(tab))
            self.presence.forget_cells()
            self._broadcast_presence()
            if old:
                await _close(old)
            self._start_lab()

    def _adopt(self) -> None:
        """Point the operations and the files at the open lab."""
        self.operations = self._lab_operations()
        if self.lab is None:
            self._files_app = _no_files
            return
        if self.lab.telemetry is None:
            self.lab.telemetry = LabTelemetry(
                self.events, self.lab.session, self._handed_out(self.lab), self._relative(self.lab)
            )
            self.lab.session.subscribe(self.lab.telemetry)
        on_lab = _recorded(session_operations(self.lab.session, self.spawn), self.lab.telemetry)
        if self.lab.assistant:
            on_lab |= assistant_operations(self.lab.assistant, self.spawn)
        # Cell ids are positions (c01, c02, ...), the same in every lab: an operation a tab sent
        # before it heard that another lab was opened must not act on the new one.
        path = self.lab.session.files.display_path(self.lab.session.files.lab_path)
        self.operations |= {name: _for_lab(operation, path) for name, operation in on_lab.items()}
        self._files_app = StaticFiles(directory=self.lab.session.files.folder)

    def _lab_operations(self) -> dict[str, Operation]:
        async def list_labs(message: Message, tab: str) -> Reply:
            return {"labs": self.labs()}

        async def open_lab(message: Message, tab: str) -> Reply:
            path = self.lab_path(field(message, "path", str))
            opens = work_file(path, self._authoring)
            relative = opens.relative_to(self.root).as_posix()
            already_open = self.lab is not None and self.lab.session.files.lab_path == opens
            if not already_open and (elsewhere := await asyncio.to_thread(self._open_elsewhere, relative)):
                raise OperationError("lab_open_elsewhere", open_elsewhere_message(relative, *elsewhere))
            await self.open(path)
            return None

        async def copy_lab(message: Message, tab: str) -> Reply:
            if self.lab and message.get("lab") not in (None, self._relative(self.lab)):
                raise OperationError("lab_changed", "Another lab was opened meanwhile; nothing was copied.")
            return self.copy(field(message, "owner", str))

        async def terminal_run(message: Message, tab: str) -> Reply:
            # `execute`: press Enter after pasting; without it the code waits there to be edited.
            code, execute = field(message, "code", str), field(message, "execute", bool, True)
            try:
                busy = await asyncio.to_thread(self.terminal.paste, code, execute, self.lab_environment)
            except TerminalUnavailable as error:
                raise OperationError("terminal_unavailable", str(error)) from error
            # `busy`: a program in the foreground (`inspect view`, python) kept anything from being pasted.
            return {"ran": execute and busy is None, "busy": busy}

        async def terminal_end(message: Message, tab: str) -> Reply:
            await asyncio.to_thread(self.terminal.end)
            return None

        async def add_port(message: Message, tab: str) -> Reply:
            try:
                self.ports.add(field(message, "port", int))
            except ValueError as error:
                raise OperationError("invalid_port", str(error)) from error
            return None

        async def remove_port(message: Message, tab: str) -> Reply:
            self.ports.remove(field(message, "port", int))
            return None

        async def stop_server(message: Message, tab: str) -> Reply:
            port = field(message, "port", int)
            server = next((f.server for f in self.ports.forwards if f.port == port and f.server), None)
            if server:  # else it stopped meanwhile
                await asyncio.to_thread(self.servers.stop, server)
            return None

        async def hint_opened(message: Message, tab: str) -> Reply:
            # For the instructors only: which hints people need (see core/telemetry.py).
            if self.lab and self.lab.telemetry:
                summary = field(message, "summary", str, "")[:200]
                self.lab.telemetry.record("hint_opened", field(message, "cell", str), summary=summary)
            return None

        async def set_name(message: Message, tab: str) -> Reply:
            self.presence.name(tab, field(message, "name", str))
            self._broadcast_presence()
            return None

        async def set_focus(message: Message, tab: str) -> Reply:
            # `cell` is null when the tab is in no cell.
            self.presence.focus(tab, field(message, "cell", (str, type(None)), None))
            self._broadcast_presence()
            return None

        return {
            "list_labs": list_labs,
            "open_lab": open_lab,
            "copy_lab": copy_lab,
            "terminal_run": terminal_run,
            "terminal_end": terminal_end,
            "add_port": add_port,
            "remove_port": remove_port,
            "stop_server": stop_server,
            "hint_opened": hint_opened,
            "set_name": set_name,
            "set_focus": set_focus,
        }

    def _relative(self, lab: OpenLab) -> str:
        return self._in_root(lab.session.files.lab_path)

    def _handed_out(self, lab: OpenLab) -> str:
        """The handed-out lab that is being worked on, whoever's copy of it is open."""
        opened = lab.session.files.lab_path
        return self._in_root(handed_out_lab(opened, lab.session.notebook.settings) or opened)

    def _in_root(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix() if path.is_relative_to(self.root) else str(path)

    # ---- the terminal's Python environment ----

    @property
    def lab_environment(self) -> Path | None:
        """The virtual environment the open lab's code runs in: a new terminal session starts in it."""
        return self.lab.session.environment if self.lab else None

    def terminal_environment(self) -> str:
        """The one the terminal session started in, shown as a lab's is (`environment`); "" if none."""
        found = self.terminal.environment()
        if found is None:
            return ""
        return str(found.relative_to(self.root)) if found.is_relative_to(self.root) else str(found)

    # ---- copies, to work on alone ----

    def copy(self, owner: str) -> dict[str, Any]:
        """Copy the open lab, as it is on screen, to `<lab>_<owner>_answers.py` next to it.

        Replies with the copy's path and the command that opens it in a second Workspace.
        """
        if self.lab is None:
            raise OperationError("no_lab", "No lab is open to copy.")
        # The owner's name, made one an instance can have: the command shown must run as is.
        name = name_for(owner)
        if not name:
            raise OperationError("bad_request", "Give a name with letters or digits for the copy.")
        session = self.lab.session
        opened = session.files.lab_path
        # Named after the handed-out lab, so a copy of a copy is another copy of the lab.
        lab = handed_out_lab(opened, session.notebook.settings) or opened
        path = answers_path(lab if is_handed_out(lab) else lab.with_suffix(""), name)
        # Numbered as file managers number copies: "Monitoring (2)", then "Monitoring (3)".
        settings = [settings_of(answers) for answers in opened.parent.glob(f"*{ANSWERS_SUFFIX}")]
        taken = {found.title for found in settings if found}
        title = _copy_title(session.snapshot()["title"], taken)
        try:
            session.copy_to(path, title)
        except FileExistsError:
            raise OperationError("lab_exists", f"{path.name} already exists; choose another name.") from None
        relative = self._in_root(path)
        # A Workspace of its own, named after the copy's owner: its own port, terminal and Python.
        return {"path": relative, "command": f"aisb-workspace --name {name} {relative}"}

    # ---- views: the pages the assistant made for the open lab (core/views.py) ----

    def view_folder(self, name: str) -> Path | None:
        """The folder to serve at `view-<name>.localhost`; None unless the open lab has that view."""
        return self.lab.session.views.folder_of(name) if self.lab else None

    def view_requested(self, name: str) -> None:
        """Something of the view was asked for: the first time, somebody opened it."""
        if self.lab and self.lab.telemetry:
            self.lab.telemetry.view_opened(name, "files")

    def port_requested(self, port: int) -> None:
        """Something was asked for on a forwarded port: if it is a view's, somebody opened that view."""
        server = next((forward.server for forward in self.ports.forwards if forward.port == port), None)
        if server and self.lab and self.lab.telemetry and server.lab == self._relative(self.lab):
            self.lab.telemetry.view_opened(server.name, "server")

    # ---- files next to the open lab, so instructions can show `![](resources/plot.png)` ----

    async def serve_file(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve a file of the lab's folder, in a sandbox: anything but a PDF.

        Labs write HTML and SVG (reports, plots, model output) that may be adversarial. Opened
        from here, they would run with Workspace's own origin and could drive it through its
        WebSocket. The sandbox gives them an origin of their own (its WebSocket is refused); their
        scripts, forms and downloads still work, so an exported interactive chart still does.
        Every type gets it, not only the known documents: a browser also runs script in XML types
        it renders as pages (MathML, XSLT, feeds). Only PDFs go without: Chrome shows none in a
        sandbox, and its viewer runs no script of the file's. Images in instructions load as
        before: these headers only bind a page opened on its own.
        """

        async def sending(message: ASGIMessage) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                content_type = dict(headers).get(b"content-type", b"").split(b";")[0].strip().lower()
                headers.append((b"x-content-type-options", b"nosniff"))
                if content_type != b"application/pdf":
                    headers.append((b"content-security-policy", _FILE_SANDBOX))
                message = {**message, "headers": headers}
            await send(message)

        # A browser that does not open view-<name>.localhost loads a view from here (ui/src/views/).
        if self.lab and (view := self.lab.session.views.at(scope["path"].removeprefix("/files/"))):
            self.view_requested(view)
        await self._files_app(scope, receive, sending)


# Operations whose use the instructors want to see: reaching for help.
_RECORDED_OPERATIONS = {
    "get_solution": "solution_viewed",
    "apply_solution": "solution_applied",
    "reset_cell": "cell_reset",
}


def _recorded(operations: dict[str, Operation], telemetry: LabTelemetry) -> dict[str, Operation]:
    """The operations, with those in _RECORDED_OPERATIONS also recorded once they succeed."""

    def recording(operation: Operation, event: str) -> Operation:
        async def recorded(message: Message, tab: str) -> Reply:
            reply = await operation(message, tab)
            telemetry.record(event, str(message.get("id")))
            return reply

        return recorded

    return {
        name: recording(operation, _RECORDED_OPERATIONS[name]) if name in _RECORDED_OPERATIONS else operation
        for name, operation in operations.items()
    }


def _for_lab(operation: Operation, path: str) -> Operation:
    """`operation`, refused with `lab_changed` when the message names a lab other than `path`.

    Pages send the lab they show as `lab`; a message without one (another client) is not checked.
    """

    async def checked(message: Message, tab: str) -> Reply:
        named = message.get("lab")
        if named is not None and named != path:
            raise OperationError("lab_changed", f"This was meant for {named}, but {path} is open now.")
        return await operation(message, tab)

    return checked


def open_elsewhere_message(lab: str, instance: str, port: int) -> str:
    """Why a lab cannot be opened here: another Workspace of the checkout has it open."""
    which = f"the Workspace “{instance}”" if instance else "this checkout's main Workspace"
    return f"{lab} is open in {which}, at http://localhost:{port}/. Open it there, or open another lab here."


def _version() -> str:
    try:
        return importlib.metadata.version("aisb-workspace")
    except importlib.metadata.PackageNotFoundError:
        return "unknown"


# Documents that can run script when opened on their own. PDFs are not among them: Chrome will
# not show a PDF in a sandboxed page.
_FILE_SANDBOX = b"sandbox allow-scripts allow-popups allow-forms allow-downloads"


async def _close(lab: OpenLab) -> None:
    """Save the lab and stop its kernel and assistant. A failure is logged: the next lab opens regardless."""
    try:
        if lab.following:
            lab.following.cancel()
        if lab.assistant:
            await lab.assistant.close()
        await lab.session.close()
    except Exception:
        log.exception("Closing %s failed", lab.session.files.lab_path)


# The number a copy's title ends with: "Monitoring (2)".
_COPY_NUMBER = re.compile(r" \(\d+\)$")


def _copy_title(title: str, taken: set[str | None]) -> str:
    """The title with the first number from 2 that no lab next to it has. A copy of a copy
    is numbered like any other copy of the original: "Monitoring (3)", not "Monitoring (2) (2)".
    """
    base = _COPY_NUMBER.sub("", title)
    number = 2
    while f"{base} ({number})" in taken:
        number += 1
    return f"{base} ({number})"


async def _no_files(scope: Scope, receive: Receive, send: Send) -> None:
    await PlainTextResponse("No lab is open.", status_code=404)(scope, receive, send)


def _log_failure(task: asyncio.Task[Any]) -> None:
    if not task.cancelled() and task.exception():
        log.error("Background work failed", exc_info=task.exception())
