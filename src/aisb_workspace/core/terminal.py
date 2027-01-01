"""The participant's terminal: one tmux session, shown at the bottom of the page.

Labs need a terminal too (git, `inspect view`, installing a package). Workspace
keeps one named tmux session per repository. The browser's terminal panel
attaches to it; closing the panel only detaches, so what runs there keeps
running, and the same session comes back next time, even after Workspace is
restarted. Only "End session" ends it. Two people in one Workspace see the
same session, as two tmux clients do.

Code from the page (a lab's shell snippet, a command the assistant proposed)
is pasted into the session with tmux's bracketed paste, so a multi-line
snippet arrives as one piece; with `execute`, Enter follows.

A new session starts in the lab's Python environment, the one its code runs in:
once the shell is ready, Workspace sources the environment's `activate` script
there, as VS Code does, so `python`, `pip` and `inspect` are the lab's. The
session records which environment that was, so the page can tell when a lab
opened later needs another one and offer to start the session again in it.

The assistant can read what the session shows (`capture`), to answer
questions about it. It does not type into it: it proposes commands, and the
participant runs them.
"""

import asyncio
import fcntl
import os
import pty
import re
import shlex
import shutil
import signal
import struct
import subprocess
import termios
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from .instance import DEFAULT
from .ports import short_command

# What the terminal emulator in the browser (xterm.js) understands.
_TERM = "xterm-256color"
# Shells: with one of these in the foreground, the terminal is at a prompt and can take a command.
# Only where /proc cannot tell (macOS); Linux compares process groups instead.
_SHELLS = {"bash", "zsh", "sh", "dash", "fish", "ksh"}
# Where a session records the virtual environment it started in, in tmux's environment of the session.
_ENVIRONMENT = "VIRTUAL_ENV"
# What `clear` writes: cursor home, then erase the screen and the scrollback (which tmux honours).
_CLEAR = r"'\033[H\033[2J\033[3J'"
# Control characters other than tab and newline, C1 controls included.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class TerminalUnavailable(RuntimeError):
    """tmux is not installed; the message says how to get it."""


class Terminal:
    def __init__(self, root: Path, instance: str = DEFAULT):
        self.root = root
        self.session = session_name(root, instance)

    @property
    def available(self) -> bool:
        return shutil.which("tmux") is not None

    def ensure(self, environment: Path | None = None) -> None:
        """Start the session (in the repository's folder) unless it is running already.

        A new session starts in `environment`, a virtual environment (see `_activate`).
        """
        if not self.available:
            raise TerminalUnavailable(
                "The terminal needs tmux, which is not installed on this machine. "
                "Install it (on Ubuntu: apt-get install tmux) and open the terminal again."
            )
        if self._tmux("has-session", "-t", self._target).returncode == 0:
            return
        created = self._tmux("new-session", "-d", "-s", self.session, "-c", str(self.root))
        if created.returncode != 0:
            # Another request (a Run, a partner's panel) may have created it a moment ago.
            if self._tmux("has-session", "-t", self._target).returncode == 0:
                return
            raise subprocess.CalledProcessError(
                created.returncode, created.args, created.stdout, created.stderr
            )
        # Sized by the browser that typed last, not shrunk to the smallest of several browsers.
        self._tmux("set-option", "-t", self.session, "window-size", "latest")
        # The panel's header names the session; tmux's own status line would repeat it.
        self._tmux("set-option", "-t", self.session, "status", "off")
        if environment:
            # The session's own copy of VIRTUAL_ENV records the environment it started in (see
            # `environment`), whatever the participant activates in it later. Set after the
            # session is made, not with `new-session -e`, which tmux has only from 3.2.
            self._tmux("set-environment", "-t", self._target, _ENVIRONMENT, str(environment))
        # Until the new shell is ready it takes a paste as plain typing, where each newline
        # runs a line: wait (briefly) for it to draw its prompt.
        for _ in range(40):
            if self._tmux("capture-pane", "-p", "-t", self._pane).stdout.strip():
                break
            time.sleep(0.05)
        if environment:
            self._activate(environment)

    def environment(self) -> Path | None:
        """The virtual environment the running session started in; None if none (or no session)."""
        if not self.available:
            return None
        shown = self._tmux("show-environment", "-t", self._target, _ENVIRONMENT).stdout.strip()
        # "VIRTUAL_ENV=/path" when set; "-VIRTUAL_ENV", or nothing, when not.
        name, equals, value = shown.partition("=")
        return Path(value) if name == _ENVIRONMENT and equals and value else None

    def attach(
        self,
        cols: int,
        rows: int,
        on_output: Callable[[bytes], None],
        on_exit: Callable[[], None],
        environment: Path | None = None,
    ) -> "Pty":
        """A tmux client on the session, for one browser tab. Closing it detaches; the session stays.

        A new session starts in `environment` (see `ensure`).
        """
        self.ensure(environment)
        # -u: the browser's terminal is UTF-8 whatever this machine's locale says; without it a
        # client with no UTF-8 locale shows every non-ASCII character as "_".
        return Pty(
            ["tmux", "-u", "attach-session", "-t", self._target], self.root, cols, rows, on_output, on_exit
        )

    def paste(self, code: str, execute: bool, environment: Path | None = None) -> str | None:
        """Put `code` into the session as if pasted, and press Enter if `execute`.

        Only at a shell prompt: with a program in the foreground (`inspect view`, Python,
        ssh), the lines would go to it, and each newline would run one there. Then nothing
        is pasted, and what is in the way is returned, for the participant to be told.
        A new session starts in `environment` (see `ensure`).
        """
        self.ensure(environment)
        busy = self.busy()
        if busy is not None:
            return busy
        # Control characters other than tab and newline have no place in a command, and an
        # escape sequence could end the bracketed paste early and run what follows it.
        code = _CONTROL.sub("", code).rstrip("\n")
        # A buffer of its own: two pastes at once would otherwise delete each other's.
        buffer = f"aisb-workspace-{uuid.uuid4().hex}"
        self._tmux("load-buffer", "-b", buffer, "-", input=code, check=True)
        # -p: bracketed paste, so a shell takes several lines as one input; -d: delete the buffer after.
        self._tmux("paste-buffer", "-p", "-d", "-b", buffer, "-t", self._pane, check=True)
        if execute:
            self._tmux("send-keys", "-t", self._pane, "Enter", check=True)
        return None

    def busy(self) -> str | None:
        """What is in the foreground of the terminal if it is not a shell: None at a prompt.

        tmux's copy mode (scrolled back through the output) is left first: it only changes the view.
        """
        state = self._tmux(
            "display-message", "-p", "-t", self._pane, "#{pane_in_mode} #{pane_pid} #{pane_current_command}"
        )
        if state.returncode != 0:
            return None
        in_mode, shell, command = (state.stdout.rstrip("\n").split(" ", 2) + ["", ""])[:3]
        if in_mode == "1":
            self._tmux("send-keys", "-t", self._pane, "-X", "cancel")
        foreground = _foreground_group(int(shell)) if shell.isdigit() else None
        if foreground is None:  # no /proc (macOS): go by the program's name
            return None if command.lstrip("-") in _SHELLS else command or "another program"
        if foreground == int(shell):
            return None  # the shell itself is in the foreground: at its prompt
        # tmux names the program (`python3`); its command line says what it is (`inspect view …`).
        return short_command(foreground) or command or "another program"

    def capture(self, lines: int) -> str:
        """The last `lines` lines the session shows (scrollback included); "" if it is not running."""
        if not self.available or self._tmux("has-session", "-t", self._target).returncode != 0:
            return ""
        # -J joins lines that were wrapped only because the terminal was narrow.
        shown = self._tmux("capture-pane", "-p", "-J", "-t", self._pane, "-S", f"-{lines}")
        return shown.stdout.rstrip("\n") + "\n" if shown.stdout.strip() else ""

    def processes(self) -> list[int]:
        """The shells of the session's panes: whatever the participant runs there descends from one."""
        if not self.available:
            return []
        # -s: every pane of every window in the session.
        panes = self._tmux("list-panes", "-s", "-t", self._target, "-F", "#{pane_pid}")
        return [int(pid) for pid in panes.stdout.split() if pid.isdigit()] if panes.returncode == 0 else []

    def end(self) -> None:
        """End the session, and with it what runs in it. The next attach starts a new one."""
        if self.available:
            self._tmux("kill-session", "-t", self._target)

    def _activate(self, environment: Path) -> None:
        """Activate the environment in the new session's shell, then clear the screen.

        Setting PATH for the session is not enough: tmux starts a login shell, whose startup
        files (/etc/profile on Ubuntu) set PATH afresh. The leading space keeps the line out
        of the shell's history (bash's default HISTCONTROL on Ubuntu ignores such lines).

        Only the shell's own commands run here (`source`, `printf`, not `clear`): a Run sent
        meanwhile would find any other program in the foreground and be refused as busy.
        """
        shell = self._tmux("display-message", "-p", "-t", self._pane, "#{pane_current_command}")
        script = "activate.fish" if shell.stdout.strip().lstrip("-") == "fish" else "activate"
        command = f" source {shlex.quote(str(environment / 'bin' / script))} && printf {_CLEAR}"
        self._tmux("send-keys", "-t", self._pane, "-l", command)
        self._tmux("send-keys", "-t", self._pane, "Enter")

    @property
    def _target(self) -> str:
        # "=" asks for exactly this session, not one whose name merely starts the same.
        return f"={self.session}"

    @property
    def _pane(self) -> str:
        """The session's current pane, for commands that act on a pane."""
        return f"{self._target}:"

    def _tmux(
        self, *arguments: str, input: str | None = None, check: bool = False
    ) -> subprocess.CompletedProcess[str]:
        return tmux(*arguments, input=input, check=check)


def tmux(*arguments: str, input: str | None = None, check: bool = False) -> subprocess.CompletedProcess[str]:
    # -u: names and output are UTF-8 whatever this machine's locale says.
    return subprocess.run(
        ["tmux", "-u", *arguments], input=input, capture_output=True, encoding="utf-8", check=check
    )


def session_name(root: Path, instance: str = DEFAULT) -> str:
    """`workspace-aisb` for ~/aisb: one session per repository, so pairs sharing an account on
    one machine (a checkout each, as in ~/user3/aisb) do not share a terminal.

    A checkout outside the home directory is named by its whole path, so two with the same
    folder name do not share one either. A named instance (see core/instance.py) has a
    session of its own: `workspace-aisb@alice`. `@` never comes from a path, so no
    checkout's default session can take that name.
    """
    resolved = root.resolve()
    try:
        where = resolved.relative_to(Path.home().resolve())
    except ValueError:
        where = resolved
    base = "workspace-" + (re.sub(r"[^A-Za-z0-9_-]+", "-", where.as_posix()).strip("-") or "home")
    return f"{base}@{instance}" if instance else base


class Pty:
    """A program on a pseudo-terminal: its output goes to `on_output`, `write` types into it."""

    def __init__(
        self,
        command: list[str],
        cwd: Path,
        cols: int,
        rows: int,
        on_output: Callable[[bytes], None],
        on_exit: Callable[[], None],
    ):
        self._master, follower = pty.openpty()
        self._set_size(cols, rows)
        self._process = subprocess.Popen(
            command,
            stdin=follower,
            stdout=follower,
            stderr=follower,
            cwd=cwd,
            env={**os.environ, "TERM": _TERM},
            # Its own session, away from Workspace's signals. The terminal does not become its
            # controlling terminal, so it is not told of a new size: resize() signals it.
            start_new_session=True,
        )
        os.close(follower)
        self._on_output, self._on_exit = on_output, on_exit
        self._loop = asyncio.get_running_loop()
        self._loop.add_reader(self._master, self._read)
        self._closed = False

    def write(self, data: bytes) -> None:
        if not self._closed:
            os.write(self._master, data)

    def resize(self, cols: int, rows: int) -> None:
        self._set_size(cols, rows)
        if self._process.poll() is None:
            self._process.send_signal(signal.SIGWINCH)  # look at the terminal's size again

    def _set_size(self, cols: int, rows: int) -> None:
        size = struct.pack("HHHH", max(rows, 1), max(cols, 1), 0, 0)
        fcntl.ioctl(self._master, termios.TIOCSWINSZ, size)

    def close(self) -> None:
        """Stop the program (for tmux: detach this client) and free the terminal."""
        if self._closed:
            return
        self._closed = True
        self._loop.remove_reader(self._master)
        if self._process.poll() is None:
            self._process.terminate()
        os.close(self._master)

    def _read(self) -> None:
        try:
            data = os.read(self._master, 65536)
        except OSError:
            data = b""  # the program ended: Linux reports that as an error on the terminal
        if data:
            self._on_output(data)
            return
        self.close()
        self._process.wait()
        self._on_exit()


def _foreground_group(shell: int) -> int | None:
    """The process group in the foreground of `shell`'s terminal; None where /proc cannot say.

    The shell's own group means it waits at its prompt: this holds whatever the shell is called.
    """
    try:
        stat = Path(f"/proc/{shell}/stat").read_text()
    except OSError:
        return None
    # After the command name in parentheses: state, ppid, pgrp, session, tty, foreground group.
    foreground = int(stat.rsplit(")", 1)[1].split()[5])
    return foreground if foreground > 0 else None
