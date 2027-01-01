"""Ports on this machine the participant's browser can open through Workspace.

Labs start web servers in the terminal (`inspect view` in 2.2). Workspace runs on
a remote machine, so the participant's browser cannot reach those servers: only
Workspace's own port is forwarded over SSH. Workspace relays them instead, at
`http://<port>.localhost:<Workspace's port>/` (see server/proxy.py). This module
decides which ports it relays: "the forwarded ports".

- A server started in Workspace's terminal is forwarded as soon as it listens:
  its process descends from the tmux session (see core/terminal.py). That is how
  `inspect view` appears without the participant doing anything.
- So is one the assistant started for a view: it runs in a tmux session of its own
  (core/servers.py), and the list says which view it is for.
- The participant can forward any other port (a container's, say), and remove
  any port from the list. Both choices are kept in the repository's
  `.aisb-workspace/ports.json`, so they survive a restart of Workspace. Servers in
  the terminal survive it anyway, since tmux keeps them running.

Only listeners of this user, on the loopback or wildcard address, are found:
`/proc/net/tcp` lists every socket of the machine with its owner's user id.
"""

import asyncio
import ipaddress
import json
import logging
import os
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)

# How often the listening ports are checked, in seconds.
SCAN_INTERVAL = 1.0
# State of a TCP socket that listens, in /proc/net/tcp.
_LISTEN = "0A"


@dataclass(frozen=True)
class Listener:
    """A port some program of this user listens on."""

    port: int
    # The listening sockets (inode numbers): a new program on the same port has new ones.
    sockets: frozenset[int]
    # It listens on every address of the machine, not only on loopback.
    any_address: bool = False


@dataclass(frozen=True)
class Server:
    """A server the assistant started (core/servers.py): the lab it is for, and the view's name."""

    # The lab file, relative to the repository.
    lab: str
    name: str


@dataclass(frozen=True)
class Owner:
    """The program behind a listener, as far as it can be found."""

    # Its command line, shortened: "inspect view --log-dir logs".
    label: str
    # Whether it was started in Workspace's terminal, or by the assistant as `server`.
    in_terminal: bool
    server: Server | None = None


@dataclass(frozen=True)
class Forward:
    """A port Workspace relays, as the interface lists it."""

    port: int
    label: str
    # Forwarded by the participant, rather than found in the terminal.
    added: bool
    # Something listens on it now.
    listening: bool
    # Set if the assistant started it, for one of its views.
    server: Server | None = None


# Finds this user's listeners; replaced in tests.
FindListeners = Callable[[], list[Listener]]
# The processes whose servers are forwarded: the terminal's shells (None), and the assistant's servers.
Processes = Mapping[int, Server | None]
# Finds the programs behind listeners, and which of these processes started them; replaced in tests.
FindOwners = Callable[[list[Listener], Processes], dict[Listener, Owner]]


class Ports:
    def __init__(
        self,
        state_file: Path,
        processes: Callable[[], Processes],
        on_change: Callable[[], None] = lambda: None,
        skip: Iterable[int] = (),
        find_listeners: "FindListeners | None" = None,
        find_owners: "FindOwners | None" = None,
    ):
        self._state_file = state_file
        self._processes = processes
        self._on_change = on_change
        # Ports never forwarded: Workspace's own, which would relay to itself.
        self._skip = set(skip)
        self._find_listeners = find_listeners or find_listeners_on_this_machine
        self._find_owners = find_owners or find_owners_on_this_machine
        saved = self._load()
        # Forwarded by the participant.
        self._added: set[int] = set(saved.get("added", []))
        # Found in the terminal but removed by the participant: not forwarded until the port closes.
        self._removed: set[int] = set(saved.get("removed", []))
        self._listening: dict[int, Listener] = {}
        self._owners: dict[Listener, Owner] = {}
        self._forwards: list[Forward] = []

    # ---- what the interface shows and changes ----

    @property
    def forwards(self) -> list[Forward]:
        return self._forwards

    def is_forwarded(self, port: int) -> bool:
        return any(forward.port == port for forward in self._forwards)

    def add(self, port: int) -> None:
        if not 0 < port < 65536:
            raise ValueError(f"{port} is not a port number: ports go from 1 to 65535.")
        if port in self._skip:
            raise ValueError(f"Port {port} is Workspace itself.")
        self._removed.discard(port)
        if not self._found(port):
            self._added.add(port)
        self._save()
        self._update()

    def remove(self, port: int) -> None:
        self._added.discard(port)
        if self._found(port):
            self._removed.add(port)
        self._save()
        self._update()

    # ---- following the machine ----

    async def follow(self) -> None:
        """Check the listening ports every SCAN_INTERVAL seconds, until cancelled."""
        while True:
            try:
                # Reading /proc and asking tmux block, so they run in a thread; the list changes here.
                self._take(*await asyncio.to_thread(self._look))
            except Exception:  # a failed check must not end the following
                log.exception("Checking the listening ports failed")
            await asyncio.sleep(SCAN_INTERVAL)

    async def look_now(self) -> None:
        """Check the listening ports without waiting for the next time."""
        self._take(*await asyncio.to_thread(self._look))

    def scan(self) -> None:
        """Check the listening ports once."""
        self._take(*self._look())

    def _look(self) -> tuple[dict[int, Listener], dict[Listener, Owner]]:
        """The listeners now, and their programs: only new listeners' programs are looked up."""
        listening = {
            listener.port: listener for listener in self._find_listeners() if listener.port not in self._skip
        }
        known = self._owners
        new = [listener for listener in listening.values() if listener not in known]
        owners = {listener: known[listener] for listener in listening.values() if listener in known}
        if new:
            found = self._find_owners(new, self._processes())
            # A listener whose program cannot be found is remembered as such, not looked for every time.
            owners |= {listener: found.get(listener, Owner(label="", in_terminal=False)) for listener in new}
        return listening, owners

    def _take(self, listening: dict[int, Listener], owners: dict[Listener, Owner]) -> None:
        self._listening, self._owners = listening, owners
        # A removal lasts while its port stays open: the next server there is forwarded again.
        if not self._removed <= listening.keys():
            self._removed &= listening.keys()
            self._save()
        self._update()

    # ---- inner workings ----

    def _found(self, port: int) -> bool:
        """Whether the port is forwarded by itself: it was started in the terminal or by the assistant."""
        listener = self._listening.get(port)
        owner = self._owners.get(listener) if listener else None
        return owner is not None and (owner.in_terminal or owner.server is not None)

    def _update(self) -> None:
        """Work out the list again, and tell the interface if it changed."""
        found = {port for port in self._listening if self._found(port)} - self._removed
        forwards = []
        for port in sorted(found | self._added):
            listener = self._listening.get(port)
            owner = self._owners.get(listener) if listener else None
            forwards.append(
                Forward(
                    port=port,
                    label=owner.label if owner else "",
                    added=port not in found,
                    listening=listener is not None,
                    server=owner.server if owner else None,
                )
            )
        if forwards != self._forwards:
            self._forwards = forwards
            self._on_change()

    def _load(self) -> dict[str, list[int]]:
        try:
            saved = json.loads(self._state_file.read_text())
            return {key: [int(port) for port in saved.get(key, [])] for key in ("added", "removed")}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, TypeError, AttributeError):
            log.warning("Ignoring %s, which could not be read", self._state_file)
            return {}

    def _save(self) -> None:
        try:
            self._state_file.parent.mkdir(parents=True, exist_ok=True)
            saved = {"added": sorted(self._added), "removed": sorted(self._removed)}
            self._state_file.write_text(json.dumps(saved) + "\n")
        except OSError:
            log.warning("Could not save the forwarded ports to %s", self._state_file)


def as_event(forwards: list[Forward]) -> dict[str, object]:
    """The `ports` event: every forwarded port, for the interface's list."""
    return {"type": "ports", "forwards": [asdict(forward) for forward in forwards]}


# ---- reading /proc (Linux) ----


def find_listeners_on_this_machine() -> list[Listener]:
    """This user's TCP listeners on the loopback or wildcard address, from /proc/net/tcp and tcp6."""
    sockets: dict[int, set[int]] = {}
    any_address: set[int] = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            lines = Path(table).read_text().splitlines()[1:]
        except OSError:
            continue  # no IPv6 on this machine, or not Linux
        for line in lines:
            fields = line.split()
            local, state, uid, inode = fields[1], fields[3], int(fields[7]), int(fields[9])
            if state != _LISTEN or uid != os.getuid():
                continue
            hex_address, hex_port = local.split(":")
            address, port = _address(hex_address), int(hex_port, 16)
            # A connection to localhost reaches only these.
            if address.is_loopback or address.is_unspecified:
                sockets.setdefault(port, set()).add(inode)
            if address.is_unspecified:
                any_address.add(port)
    return [Listener(port, frozenset(inodes), port in any_address) for port, inodes in sockets.items()]


def _address(hex_address: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """An address in /proc/net/tcp.

    The kernel writes each 32-bit word of the address in the machine's byte order (little-endian here).
    """
    raw = bytes.fromhex(hex_address)
    words = [raw[i : i + 4][::-1] for i in range(0, len(raw), 4)]
    address = ipaddress.ip_address(b"".join(words))
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped
    return address


def find_owners_on_this_machine(listeners: list[Listener], started: Processes) -> dict[Listener, Owner]:
    """The program behind each listener: the process holding its socket, found through /proc/<pid>/fd.

    Only this user's processes can be looked into, which is all a listener found here can belong to.
    """
    wanted = {inode: listener for listener in listeners for inode in listener.sockets}
    holders: dict[Listener, int] = {}
    for pid in _processes():
        try:
            links = [os.readlink(f"/proc/{pid}/fd/{fd}") for fd in os.listdir(f"/proc/{pid}/fd")]
        except OSError:
            continue  # another user's process, or one that has ended
        for link in links:
            if link.startswith("socket:[") and (listener := wanted.get(int(link[8:-1]))):
                holders.setdefault(listener, pid)
    owners = {}
    for listener, pid in holders.items():
        ancestor = _ancestor_among(pid, started)
        server = started[ancestor] if ancestor else None
        owners[listener] = Owner(short_command(pid), ancestor is not None and server is None, server)
    return owners


def holder_of(port: int) -> str | None:
    """The command line of this user's program listening on `port`, if it can be found (Linux only)."""
    listeners = [listener for listener in find_listeners_on_this_machine() if listener.port == port]
    owners = find_owners_on_this_machine(listeners, {})
    return next((owner.label for owner in owners.values()), None)


def _processes() -> list[int]:
    return [int(name) for name in os.listdir("/proc") if name.isdigit()]


def is_running(pid: int) -> bool:
    """Whether the process runs (Linux only). One that has ended stays listed until its parent asks."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat[stat.rindex(")") + 2] != "Z"


def descendants(pid: int) -> list[int]:
    """The process and all it started, as far as they still descend from it (Linux only)."""
    try:
        return [process for process in _processes() if _ancestor_among(process, {pid})]
    except FileNotFoundError:
        return []


def _ancestor_among(pid: int, ancestors: Container[int]) -> int | None:
    """The one of `ancestors` (the terminal's shells, the assistant's servers) that started `pid`, if any.

    Not through a Workspace started there (a copy's, with --foreground): its own port and its
    kernels' are no servers of the participant's, and that Workspace relays its own.
    """
    while pid > 1:
        if pid in ancestors:
            return pid
        if _is_workspace(pid):
            return None
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return None
        # "pid (command) state ppid …": the command may hold spaces and parentheses.
        pid = int(stat[stat.rindex(")") + 2 :].split()[1])
    return None


def _is_workspace(pid: int) -> bool:
    """Whether the process is an aisb-workspace server: its command, or the script Python runs."""
    try:
        arguments = Path(f"/proc/{pid}/cmdline").read_text().split("\0")[:2]
    except OSError:
        return False
    return any(os.path.basename(argument) == "aisb-workspace" for argument in arguments)


def short_command(pid: int, limit: int = 60) -> str:
    """A short command line: `inspect view --log-dir logs`, not `/…/bin/python3 /…/bin/inspect view …`."""
    try:
        arguments = Path(f"/proc/{pid}/cmdline").read_text().split("\0")[:-1]
    except OSError:
        return ""
    if not arguments:
        return ""
    names = [os.path.basename(arguments[0])] + arguments[1:]
    # A Python script run by its interpreter is named by the script.
    if names[0].startswith("python") and len(names) > 1 and not names[1].startswith("-"):
        names = [os.path.basename(names[1])] + names[2:]
    label = " ".join(names)
    return label if len(label) <= limit else label[: limit - 1] + "…"
