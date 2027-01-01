"""Running a Workspace in the background, so it outlives the terminal that started it.

`aisb-workspace` starts the server detached and returns: if the participant's SSH
connection or VS Code window goes away, the lab's Python and whatever it is running
carry on. The server is a plain background process, not a tmux session (pairs sharing
an account share one tmux server, and one `tmux kill-server` would stop them all) and
not a service (pods have no systemd).
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from .core.registry import Record, running

# How large a Workspace's log may grow before the next start moves it aside.
MAX_LOG_BYTES = 1_000_000

# Run by a Python of its own: it forks, says the child's pid, and exits at once. The child
# starts a session of its own, so it has no controlling terminal and gets no SIGHUP when
# the terminal closes; with its parent gone it is no longer a descendant of the terminal's
# shell either, so another Workspace does not take its port for a server started there.
_DETACH = """
import os, sys
log, argv = sys.argv[1], sys.argv[2:]
pid = os.fork()
if pid:
    print(pid, flush=True)
    os._exit(0)
os.setsid()
output = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
nothing = os.open(os.devnull, os.O_RDONLY)
os.dup2(nothing, 0)
os.dup2(output, 1)
os.dup2(output, 2)
os.execv(argv[0], argv)
"""


def start(argv: list[str], log: Path) -> int:
    """Run `argv` (the program first) detached, its output appended to `log`; returns its pid.

    It inherits this process's environment, which carries the assistant's settings (the
    launcher from install_workspace.sh sets them before calling `aisb-workspace`).
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    if log.exists() and log.stat().st_size > MAX_LOG_BYTES:
        log.replace(log.with_name(log.name + ".1"))  # one older log is kept
    shim = subprocess.run(
        [sys.executable, "-c", _DETACH, str(log), *argv],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=True,
    )
    return int(shim.stdout.strip())


def wait_until_running(record: Record, pid: int, timeout: float) -> dict[str, Any] | None:
    """The instance's identity once it answers at its port; None if it does not within `timeout`.

    If the process ends first, it may have lost a race to the same instance started by
    someone else at the same moment (the port is the lock): that one is found then.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if identity := running(record, timeout=0.5):
            return identity
        if not is_alive(pid):
            return running(record, timeout=1.0)
        time.sleep(0.2)
    return None


def wait_until_gone(pid: int, timeout: float) -> bool:
    """Whether the process has ended within `timeout`."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not is_alive(pid):
            return True
        time.sleep(0.1)
    return False


def is_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # someone else's process: it exists
    # In a container whose first process does not reap orphans, an ended one stays a zombie.
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except (OSError, IndexError):
        return True  # no /proc (macOS): the signal check above has to do


def tail(log: Path, lines: int = 20) -> str:
    try:
        return "\n".join(log.read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return "(no log)"
