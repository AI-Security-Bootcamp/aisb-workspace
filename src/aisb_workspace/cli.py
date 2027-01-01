"""The `aisb-workspace` command.

    aisb-workspace [lab]          start this checkout's Workspace in the background, or
                                  say where it is running already
    aisb-workspace --name <name>  the same, for a Workspace of its own in this checkout
    aisb-workspace list           this checkout's Workspaces, running or not
    aisb-workspace stop [name]    stop one, and end its terminal session

Each Workspace is an instance: the checkout plus a name (see core/instance.py). It keeps
its port, its terminal session and its forwarded ports from one start to the next.
"""

import argparse
import logging
import os
import signal
import socket
import sys
from pathlib import Path
from typing import Any

import uvicorn

from . import background
from .assistant.agent import Assistant, AssistantSettings
from .config import CONFIG_FILE, ConfigError, is_valid_port, load_config
from .core.answers import NotWorkspaceAnswers, prepare_work_file, work_file
from .core.document import Notebook
from .core.files import LabFiles, repository_root, virtual_environment
from .core.instance import DEFAULT, check_name
from .core.kernel import JupyterKernel
from .core.ports import holder_of
from .core.registry import FIRST_PORT, Record, Registry, lab_open_elsewhere, running, starting_port
from .core.session import LabSession
from .core.static_help import StaticHelp
from .core.telemetry import LOG_NAME, ErrorRecorder, EventLog, state_directory
from .core.terminal import Terminal, session_name
from .labfile import LabFileError, parse_lab
from .server.access import LOOPBACK
from .server.app import create_app
from .server.workspace import OpenLab, Workspace, open_elsewhere_message

# How long `aisb-workspace` waits for a Workspace it started to answer, and for one to stop.
START_TIMEOUT = 60.0
STOP_TIMEOUT = 60.0
# How long the server waits for open connections when stopping, before it cuts them: a relayed
# response that never ends (server-sent events, say) must not keep it from saving the lab.
GRACEFUL_SHUTDOWN = 5


def main() -> None:
    command = sys.argv[1:2]
    if command == ["list"]:
        _list(_parse_list(sys.argv[2:]))
    elif command == ["stop"]:
        _stop(_parse_stop(sys.argv[2:]))
    else:
        arguments = _parse_arguments(sys.argv[1:])
        if arguments.foreground:
            _serve(arguments)
        else:
            _start(arguments)


# ---- starting ----


def _start(arguments: argparse.Namespace) -> None:
    """Start the instance in the background and print its address; if it runs, just the address."""
    config = _config()
    root, instance = _root(arguments), arguments.name or DEFAULT
    lab = _relative_lab(_work_file(arguments), root)
    registry = Registry(state_directory())

    record = registry.find(root, instance)
    if record and (identity := running(record)):
        # Never a second one, and never another lab: that would stop the partner's Python.
        _print_running(record, identity, asked_for=lab, started=False)
        return
    if lab:
        _check_lab(arguments, lab, registry, root, instance)

    record, identity = _start_server(
        arguments, registry, root, instance, _fixed_port(arguments, config, instance)
    )
    _print_running(record, identity, asked_for=lab, started=True)


def _start_server(
    arguments: argparse.Namespace, registry: Registry, root: Path, instance: str, fixed: int | None
) -> tuple[Record, dict[str, Any]]:
    """Start the server in the background, and wait until it answers at its port."""
    log = _log_file(root, instance)
    for attempt in range(2):
        port = _choose_port(registry, root, instance, fixed)
        record = Record(str(root.resolve()), instance, port)
        server = [sys.executable, "-m", "aisb_workspace.cli", *_server_options(arguments, port)]
        if identity := background.wait_until_running(record, background.start(server, log), START_TIMEOUT):
            return record, identity
        # Another program (another checkout's Workspace starting at the same moment, say) took
        # the port between the choice and the start: choose again, once.
        if attempt == 0 and fixed is None and not _is_free(port):
            continue
        break
    sys.exit(f"Workspace did not start. The end of its log ({log}):\n\n{background.tail(log)}")


def _server_options(arguments: argparse.Namespace, port: int) -> list[str]:
    """The command line of the server that `_start` runs in the background: the same choices."""
    options = ["--foreground", "--port", str(port), "--model", arguments.model, "--effort", arguments.effort]
    if arguments.lab:
        options.append(str(arguments.lab.resolve()))
    if arguments.name:
        options += ["--name", arguments.name]
    if arguments.python:
        options += ["--python", arguments.python]
    options += [
        flag
        for flag, on in (("--authoring", arguments.authoring), ("--no-assistant", arguments.no_assistant))
        if on
    ]
    return options


def _print_running(record: Record, identity: dict[str, Any], asked_for: str | None, started: bool) -> None:
    which = f"Workspace “{record.name}”" if record.name else "Workspace"
    open_lab = identity.get("lab")
    print(f"\n  AISB {which}: {open_lab or 'no lab open yet'}")
    if not started:
        print(f"  Already running, since {identity.get('started_at')} (version {identity.get('version')}).")
    if asked_for and asked_for != open_lab:
        print(f"  {asked_for} is not the lab open in it: open another lab from the page (click its title).")
    print(f"\n  Open  http://localhost:{record.port}/\n")
    print("  On a remote machine, forward the port first (VS Code does this for you):")
    print(f"    ssh -N -L {record.port}:localhost:{record.port} <host>\n")
    stop = f"aisb-workspace stop {record.name}".rstrip()
    print(
        f"  It runs in the background: closing this terminal does not stop it. `{stop}` does.\n", flush=True
    )


# ---- the server itself ----


def _serve(arguments: argparse.Namespace) -> None:
    """Run the server in this process until it is stopped (Ctrl+C, or `aisb-workspace stop`)."""
    config = _config()
    # Labs can be opened from the page too, but only from the repository Workspace starts in.
    root, instance = _root(arguments), arguments.name or DEFAULT
    registry = Registry(state_directory())
    if (record := registry.find(root, instance)) and (identity := running(record)):
        sys.exit(
            f"This Workspace runs already, at http://localhost:{record.port}/ (pid {identity.get('pid')})."
        )
    # The participant's terminal: the page shows it, and the assistant can read it.
    terminal = Terminal(root, instance)

    def open_lab(lab_path: Path) -> OpenLab:
        files = LabFiles(lab_path)
        # Like --port, a Python chosen on the command line wins over the config file.
        python = arguments.python or config.python_path(files.root)
        session = _open_session(files, python, arguments.authoring)
        assistant = None
        if not arguments.no_assistant:
            settings = AssistantSettings(model=arguments.model, effort=arguments.effort)
            assistant = Assistant(session, settings, terminal)
        return OpenLab(session, assistant)

    def open_elsewhere(lab: str) -> tuple[str, int] | None:
        return lab_open_elsewhere(registry, root, instance, lab)

    initial = None
    if arguments.lab:
        work_file = _check_lab(
            arguments, _relative_lab(_work_file(arguments), root) or "", registry, root, instance
        )
        initial = open_lab(work_file)
    port = _choose_port(registry, root, instance, _fixed_port(arguments, config, instance))
    # Events for the instructors, unless the config file turns them off (see core/telemetry.py).
    events = EventLog(state_directory() / LOG_NAME, root, instance=instance) if config.telemetry else None
    workspace = Workspace(
        root,
        open_lab,
        initial,
        terminal=terminal,
        port=port,
        events=events,
        instance=instance,
        open_elsewhere=open_elsewhere,
        authoring=arguments.authoring,
    )
    opened = (
        initial.session.files.display_path(initial.session.files.lab_path) if initial else "no lab open yet"
    )
    print(f"\n  AISB Workspace: {opened}\n  Labs in {root}\n\n  Open  http://localhost:{port}/\n")
    print("  On a remote machine, forward the port first (VS Code does this for you):")
    print(f"    ssh -N -L {port}:localhost:{port} <host>\n")
    print("  Press Ctrl+C to stop.\n", flush=True)

    # Always the loopback address: Workspace has no login (see server/access.py).
    server = uvicorn.Config(
        create_app(workspace),
        host=LOOPBACK,
        port=port,
        log_level="warning",
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN,
    )
    if events:
        # After uvicorn has set up its loggers, which would drop a handler added before.
        recorder = ErrorRecorder(events)
        for name in ("aisb_workspace", "uvicorn.error"):
            logging.getLogger(name).addHandler(recorder)
    uvicorn.Server(server).run()


# ---- list and stop ----


def _list(arguments: argparse.Namespace) -> None:
    root = repository_root(Path.cwd())
    records = [r for r in Registry(state_directory()).records() if r.root == str(root.resolve())]
    if not records:
        print(f"No Workspace has run in {root} yet. `aisb-workspace` starts one.")
        return
    rows = [("NAME", "ADDRESS", "STATE", "LAB", "STARTED", "VERSION", "TABS")]
    for record in sorted(records, key=lambda r: r.name):
        identity = running(record) or {}
        rows.append(
            (
                record.name or "(main)",
                f"http://localhost:{record.port}/",
                "running" if identity else "stopped",
                str(identity.get("lab") or "–"),
                str(identity.get("started_at") or "–"),
                str(identity.get("version") or "–"),
                str(identity.get("tabs", "–")),
            )
        )
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())


def _stop(arguments: argparse.Namespace) -> None:
    """Stop the instance cleanly (the lab saved, Python and the assistant stopped), and end its terminal.

    Its record stays, so its port stays reserved and it starts again at the same address.
    """
    root, instance = repository_root(Path.cwd()), arguments.name or DEFAULT
    which = f"Workspace “{instance}”" if instance else "This checkout's Workspace"
    record = Registry(state_directory()).find(root, instance)
    if record and (identity := running(record)):
        pid = int(identity["pid"])  # the one it gave just now, at its own port
        os.kill(pid, signal.SIGTERM)
        # Gone, not merely quiet: the server closes its port first, and saves the lab last.
        if not background.wait_until_gone(pid, STOP_TIMEOUT):
            sys.exit(
                f"{which} is still stopping after {STOP_TIMEOUT:.0f} s (pid {pid}). `kill -9 {pid}` "
                "stops it at once, but without saving the lab."
            )
        print(f"{which} stopped; its lab is saved.")
    else:
        print(f"{which} was not running.")
    Terminal(root, instance).end()


# ---- shared ----


def _config() -> Any:
    try:
        return load_config(Path.home() / CONFIG_FILE)
    except ConfigError as error:
        sys.exit(str(error))


def _root(arguments: argparse.Namespace) -> Path:
    if arguments.lab and not arguments.lab.is_file():
        sys.exit(f"No such lab file: {arguments.lab}")
    return repository_root(arguments.lab.parent if arguments.lab else Path.cwd())


def _relative_lab(lab: Path | None, root: Path) -> str | None:
    """The lab's path in the checkout, as the page and other instances name it."""
    return lab.resolve().relative_to(root.resolve()).as_posix() if lab else None


def _work_file(arguments: argparse.Namespace) -> Path | None:
    """The file that opening the given lab opens: the participant's copy (see core/answers.py)."""
    return work_file(arguments.lab.resolve(), arguments.authoring) if arguments.lab else None


def _check_lab(
    arguments: argparse.Namespace, relative: str, registry: Registry, root: Path, instance: str
) -> Path:
    """The file to open for the given lab, made if need be; stop, with the reason, if it cannot be opened."""
    if elsewhere := lab_open_elsewhere(registry, root, instance, relative):
        sys.exit(open_elsewhere_message(relative, *elsewhere))
    lab = arguments.lab
    try:
        lab = prepare_work_file(arguments.lab.resolve(), arguments.authoring)
        parse_lab(lab.read_text(encoding="utf-8"))
    except NotWorkspaceAnswers as error:
        sys.exit(str(error))
    except LabFileError as error:
        sys.exit(f"{lab} is not a valid lab file: {error}")
    return lab


def _fixed_port(arguments: argparse.Namespace, config: Any, instance: str) -> int | None:
    # The config file's port is the default instance's; a named one has a port of its own.
    return arguments.port or (config.port if instance == DEFAULT else None)


def _log_file(root: Path, instance: str) -> Path:
    """Where a Workspace running in the background writes its output: in the state folder."""
    return state_directory() / "logs" / f"{session_name(root, instance)}.log"


def _open_session(files: LabFiles, python_override: str | None, authoring: bool) -> LabSession:
    notebook = Notebook.from_lab(parse_lab(files.read_lab()))
    python = files.python(python_override, notebook.settings.python)
    # Lab code reads `__file__`, which VS Code's interactive window also defines.
    kernel = JupyterKernel(python, cwd=files.folder, startup_code=f"__file__ = {str(files.lab_path)!r}")
    # Answers from the code, in the same environment, while the kernel cannot answer.
    static_help = StaticHelp(python, files.lab_path, files.root)
    return LabSession(
        notebook,
        kernel,
        files,
        authoring=authoring,
        static_help=static_help,
        environment=virtual_environment(python),
    )


def _choose_port(registry: Registry, root: Path, instance: str, fixed: int | None) -> int:
    """The instance's port: `fixed` (--port, the config file) as given, else the one it had before.

    A first start takes the first free port from this account's starting point (see
    core/registry.py) that no other instance has; the port is then kept for the next start.
    """
    # A port someone chose is kept: moving to another would print an address they do not expect.
    if fixed is not None and not _is_free(fixed):
        sys.exit(f"Port {fixed} is in use, perhaps by another Workspace. Choose another with --port.")
    try:
        choice = registry.choose_port(root, instance, _is_free, starting_port(os.getuid()), fixed)
    except RuntimeError as error:
        sys.exit(f"{error} Choose a port with --port.")
    if choice.moved_from is not None:
        holder = holder_of(choice.moved_from) or "another program"
        print(
            f"\n  NOTE: this Workspace used to be at port {choice.moved_from}, which {holder} is using now."
            f"\n  It is at port {choice.port} instead: forward that one.",
            flush=True,
        )
    return choice.port


def _port_argument(text: str) -> int:
    if not (text.isdigit() and is_valid_port(int(text))):
        raise argparse.ArgumentTypeError(f"must be a number from 1024 to 65535, not {text!r}")
    return int(text)


def _name_argument(text: str) -> str:
    try:
        return check_name(text)
    except ValueError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def _is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((LOOPBACK, port))
        except OSError:
            return False
        return True


def _parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aisb-workspace", description="Work through an AI Security Bootcamp lab in the browser."
    )
    parser.add_argument(
        "lab",
        type=Path,
        nargs="?",
        help="the lab file to open, e.g. 2.2-monitoring/section2_workspace.py (default: choose one in the "
        "page from the labs in this repository)",
    )
    parser.add_argument(
        "--port",
        type=_port_argument,
        help=f"port to listen on, on this machine only (default: `port` in ~/{CONFIG_FILE}, else the "
        f"one this Workspace had before, else the first free one from {FIRST_PORT})",
    )
    parser.add_argument(
        "--name",
        type=_name_argument,
        help="a Workspace of its own in this checkout, with its own port and terminal (for a partner "
        "working separately, say; default: the checkout's shared one)",
    )
    parser.add_argument(
        "--python",
        help="Python that runs the lab's code: a virtual environment or an interpreter "
        f"(default: `python` in ~/{CONFIG_FILE}, else the lab's own setting; see the docs)",
    )
    parser.add_argument(
        "--authoring", action="store_true", help="for content authors: instruction cells can be edited"
    )
    defaults = AssistantSettings()
    parser.add_argument(
        "--model", default=defaults.model, help=f"model for the assistant (default: {defaults.model})"
    )
    parser.add_argument(
        "--effort",
        default=defaults.effort,
        choices=["low", "medium", "high", "xhigh", "max"],
        help=f"how hard the assistant thinks (default: {defaults.effort})",
    )
    parser.add_argument("--no-assistant", action="store_true", help="run without the built-in assistant")
    parser.add_argument(
        "--foreground",
        action="store_true",
        help="run in this terminal until Ctrl+C, instead of in the background (for development)",
    )
    return parser.parse_args(argv)


def _parse_list(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aisb-workspace list", description="List this checkout's Workspaces, running or not."
    )
    return parser.parse_args(argv)


def _parse_stop(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aisb-workspace stop",
        description="Stop one of this checkout's Workspaces (its lab is saved) and end its terminal session.",
    )
    parser.add_argument(
        "name", nargs="?", type=_name_argument, help="its name (default: the checkout's main one)"
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    main()
