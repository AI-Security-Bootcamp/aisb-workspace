"""Servers the assistant starts for its views: pages that need live data or computation.

They run in a tmux session of their own, next to the participant's terminal (core/terminal.py),
each in a window of its own. In the participant's session, `exit` would leave them in a
server's window, and "End session" would stop the servers. Like the terminal, they go on after
a disconnect and a restart of Workspace; `aisb-workspace stop` ends them.

A window is marked with the server it runs, as tmux options on the window, and found by that
mark, only in this session. Its tmux id is never kept: ids start over when tmux does, and an
old one could then mean the participant's terminal.

The port a server listens on is found through its processes (core/ports.py), not told.
"""

import asyncio
import contextlib
import os
import re
import shlex
import shutil
import signal
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from .instance import DEFAULT
from .ports import (
    Listener,
    Server,
    descendants,
    find_listeners_on_this_machine,
    find_owners_on_this_machine,
    is_running,
)
from .terminal import session_name, tmux

# How long a server may take to listen on a port, in seconds.
START_LIMIT = 20.0
# How much of a server's output is returned when it fails or is stopped.
OUTPUT_LINES = 60


class ServerFailed(RuntimeError):
    """A server did not come up. `output` is what its command printed."""

    def __init__(self, message: str, output: str):
        super().__init__(message)
        self.output = output


@dataclass(frozen=True)
class Started:
    port: int
    # It listens on every address of the machine, not only on loopback.
    any_address: bool
    # It tells browsers not to show its pages in a frame.
    unframed: bool


@dataclass(frozen=True)
class _Window:
    id: str
    shell: int  # the process the window was started with
    exited: bool
    server: Server


class Servers:
    def __init__(self, root: Path, instance: str = DEFAULT):
        self.root = root
        # "+" is in no name `session_name` makes, from a path or from an instance's name.
        self.session = f"{session_name(root, instance)}+servers"

    @staticmethod
    def supported() -> bool:
        """Whether this machine can tell which port a server listens on (Linux only)."""
        return Path("/proc/net/tcp").exists()

    async def start(
        self,
        server: Server,
        command: str,
        folder: Path,
        environment: Path | None = None,
        limit: float = START_LIMIT,
    ) -> Started:
        """Run `command` as `server`, in place of an earlier one, and wait until it listens on a port.

        `environment`: the Python virtual environment to activate for it.
        """
        if shutil.which("tmux") is None:
            raise ServerFailed("Servers need tmux, which is not installed on this machine.", "")
        await asyncio.to_thread(self.stop, server)
        await asyncio.to_thread(self._open_window, server, command, folder, environment)
        give_up_at = time.monotonic() + limit
        while True:
            window = await asyncio.to_thread(self._window, server)
            listeners = await asyncio.to_thread(self._listeners, window) if window else []
            if listeners:
                listener = min(listeners, key=lambda found: found.port)
                return Started(listener.port, listener.any_address, await _forbids_framing(listener.port))
            exited = window is None or window.exited
            if exited or time.monotonic() > give_up_at:
                output = await asyncio.to_thread(self.stop, server) or ""
                reason = "The command ended" if exited else f"It listened on no port within {limit:.0f} s"
                raise ServerFailed(f"{reason}; it is not running any more.", output)
            await asyncio.sleep(0.25)

    def stop(self, server: Server) -> str | None:
        """Stop the server and wait until it is gone; what it printed last, or None if it was not running."""
        window = self._window(server)
        if window is None:
            return None
        # -S: scrollback too; -J joins lines wrapped only because the window is narrow.
        shown = tmux("capture-pane", "-p", "-J", "-S", f"-{OUTPUT_LINES}", "-t", window.id).stdout
        processes = descendants(window.shell)
        tmux("kill-window", "-t", window.id)
        _wait_until_gone(processes)
        # tmux adds a line of its own, at the bottom of the window, once the command has ended.
        return re.sub(r"\n+Pane is dead[^\n]*\s*$", "", shown).rstrip()

    def processes(self) -> dict[int, Server]:
        """The process each server was started as: whatever it runs descends from it."""
        return {window.shell: window.server for window in self._windows() if not window.exited}

    def end(self) -> None:
        """Stop every server of this Workspace."""
        for window in self._windows():
            self.stop(window.server)

    # ---- tmux ----

    def _open_window(self, server: Server, command: str, folder: Path, environment: Path | None) -> None:
        where = ["-d", "-P", "-F", "#{window_id}", "-n", f"view-{server.name}", "-c", str(folder)]
        # The window waits until it is marked and keeps its output: a command that fails at once
        # would otherwise be gone, with its error, before that.
        wait = "sleep 60"
        opened = tmux("new-window", "-t", f"{self._target}:", *where, wait)
        if opened.returncode != 0:  # no session yet
            opened = tmux(
                "new-session", "-s", self.session, "-x", "200", "-y", "50", *where, wait, check=True
            )
        window = opened.stdout.strip()
        for option, value in (
            ("remain-on-exit", "on"),
            ("@view", server.name),
            ("@lab", server.lab),
        ):
            tmux("set-option", "-w", "-t", window, option, value, check=True)
        script = f"source {shlex.quote(str(environment / 'bin' / 'activate'))}\n" if environment else ""
        run = shlex.join(["bash", "-c", script + command])
        tmux("respawn-window", "-k", "-t", window, "-c", str(folder), run, check=True)

    def _window(self, server: Server) -> _Window | None:
        return next((window for window in self._windows() if window.server == server), None)

    def _windows(self) -> list[_Window]:
        # The lab comes last: a path may hold spaces.
        wanted = "#{window_id} #{pane_pid} #{pane_dead} #{@view} #{@lab}"
        if shutil.which("tmux") is None:
            return []
        listed = tmux("list-windows", "-t", self._target, "-F", wanted)
        windows = []
        for line in listed.stdout.splitlines() if listed.returncode == 0 else []:
            id, shell, dead, name, lab = line.split(" ", 4)
            if name:
                windows.append(_Window(id, int(shell), dead == "1", Server(lab, name)))
        return windows

    @property
    def _target(self) -> str:
        return f"={self.session}"  # exactly this session

    def _listeners(self, window: _Window) -> list[Listener]:
        owners = find_owners_on_this_machine(find_listeners_on_this_machine(), {window.shell: window.server})
        return [listener for listener, owner in owners.items() if owner.server == window.server]


async def _forbids_framing(port: int) -> bool:
    """Whether the server's start page may not be shown in Workspace's page, by its own headers."""
    try:
        async with (
            httpx.AsyncClient(trust_env=False, timeout=5, follow_redirects=True) as client,
            client.stream("GET", f"http://localhost:{port}/") as answer,
        ):
            headers = answer.headers
    except httpx.HTTPError:
        return False  # not a web page, or not yet: nothing forbids it
    policy = headers.get("content-security-policy", "").lower()
    ancestors = [rule.split()[1:] for rule in policy.split(";") if rule.split()[:1] == ["frame-ancestors"]]
    return "x-frame-options" in headers or any("*" not in allowed for allowed in ancestors)


def _wait_until_gone(processes: list[int], patience: float = 1.0) -> None:
    """Wait for a stopped server's processes; those that ignore the end of their terminal are ended."""
    for end in (None, signal.SIGTERM, signal.SIGKILL):
        for process in processes if end else []:
            with contextlib.suppress(ProcessLookupError):
                os.kill(process, end or 0)
        give_up_at = time.monotonic() + patience
        while time.monotonic() < give_up_at:
            processes = [process for process in processes if is_running(process)]
            if not processes:
                return
            time.sleep(0.05)
