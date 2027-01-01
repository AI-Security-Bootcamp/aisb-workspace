"""Where each Workspace instance listens, remembered across stops, crashes and reboots.

An instance (see core/instance.py) keeps its port: started again, it comes back at the
same address, so a participant's port forward and bookmarks keep working. The records
live in the account's state folder, not in the checkout, where `git clean -fdx` would
take them. Pairs that share one account (twenty checkouts on one machine, as on the
Lambda host) share one file; a port remembered for any instance, running or not, is
never given to another.

Different accounts on one machine cannot see each other's records, so each account
starts looking for a free port somewhere else (`starting_port`).
"""

import fcntl
import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

RECORDS_FILE = "instances.json"
# Where a running Workspace says which instance it is (server/app.py). Whether an instance
# runs is asked of its port, not read from a saved process id, which a reboot can give to
# any other program.
IDENTITY_PATH = "/.aisb-workspace/instance"
# Where the search for a free port starts for root and for the usual first user (uid 1000),
# so the address in the docs (http://localhost:8765/) stays true on single-user machines.
FIRST_PORT = 8765
# How far apart different accounts start. Ports above 32767 are where Linux picks the local
# end of outgoing connections; every start, and the search from it, stays below.
ACCOUNT_SPACING = 10
LAST_PORT = 32767


@dataclass(frozen=True)
class Record:
    root: str  # the checkout, resolved
    name: str  # the instance's name; "" for the checkout's default one
    port: int


@dataclass(frozen=True)
class PortChoice:
    port: int
    # The remembered port, when it was taken and the instance moved to `port`.
    moved_from: int | None = None


def starting_port(uid: int) -> int:
    """Where this account starts looking: 8765 for root and uid 1000, ten apart for the others."""
    return FIRST_PORT + (uid % 1000) * ACCOUNT_SPACING


class Registry:
    """The instances' records, in one JSON file. Several Workspaces may read and write it at once."""

    def __init__(self, folder: Path):
        self.path = folder / RECORDS_FILE

    def records(self) -> list[Record]:
        with self._locked():
            return self._read()

    def find(self, root: Path, name: str) -> Record | None:
        key = str(root.resolve()), name
        return next((r for r in self.records() if (r.root, r.name) == key), None)

    def choose_port(
        self, root: Path, name: str, is_free: Callable[[int], bool], start: int, fixed: int | None = None
    ) -> PortChoice:
        """The port this instance listens on, remembered for the next start.

        `fixed` (from --port or the config file) is used as given. Otherwise the remembered
        port if it is free, else the first free one from `start` that no other instance has.
        The check and the record happen under the file's lock, so two instances starting at
        once do not pick the same port.
        """
        key = str(root.resolve()), name
        with self._locked():
            records = self._read()
            mine = next((r for r in records if (r.root, r.name) == key), None)
            others = {r.port for r in records if (r.root, r.name) != key}
            moved_from = None
            if fixed is not None:
                port = fixed
            elif mine is not None and is_free(mine.port):
                port = mine.port
            else:
                port = _first_free(start, others, is_free)
                moved_from = mine.port if mine is not None else None
            kept = [r for r in records if (r.root, r.name) != key]
            self._write([*kept, Record(*key, port)])
        return PortChoice(port, moved_from)

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # A lock file of its own: the records file itself is replaced at every write.
        with open(self.path.with_suffix(".lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _read(self) -> list[Record]:
        try:
            entries = json.loads(self.path.read_text(encoding="utf-8"))
            return [Record(str(e["root"]), str(e["name"]), int(e["port"])) for e in entries]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError) as error:
            # Ports are found again from scratch; nothing else depends on the file.
            log.warning("Ignoring %s, which cannot be read: %s", self.path, error)
            return []

    def _write(self, records: list[Record]) -> None:
        # Written aside and moved into place, so a reader never sees half a file.
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}.saving")
        temporary.write_text(json.dumps([asdict(r) for r in records], indent=1), encoding="utf-8")
        temporary.replace(self.path)


def _first_free(start: int, reserved: set[int], is_free: Callable[[int], bool]) -> int:
    for port in range(start, LAST_PORT + 1):
        if port not in reserved and is_free(port):
            return port
    raise RuntimeError(f"No free port between {start} and {LAST_PORT}.")


def identity_at(port: int, timeout: float = 1.0) -> dict[str, Any] | None:
    """What the Workspace listening on `port` says it is; None if nothing there answers as one."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{IDENTITY_PATH}", timeout=timeout) as answer:
            identity = json.loads(answer.read())
    except (OSError, ValueError):  # nothing listening, another program, or no answer in time
        return None
    return identity if isinstance(identity, dict) else None


def running(record: Record, timeout: float = 1.0) -> dict[str, Any] | None:
    """The identity of `record`'s instance if it is the one listening at its port, else None."""
    identity = identity_at(record.port, timeout)
    if identity and (identity.get("checkout"), identity.get("name")) == (record.root, record.name):
        return identity
    return None


def lab_open_elsewhere(registry: Registry, root: Path, name: str, lab: str) -> tuple[str, int] | None:
    """Another running instance of this checkout that has `lab` open, as (its name, its port)."""
    resolved = str(root.resolve())
    for record in registry.records():
        if record.root != resolved or record.name == name:
            continue
        identity = running(record)
        if identity and identity.get("lab") == lab:
            return record.name, record.port
    return None
