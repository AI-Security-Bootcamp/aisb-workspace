"""The `aisb-workspace` command: open one lab file in the browser."""

import argparse
import socket
import sys
from pathlib import Path

import uvicorn

from .assistant.agent import Assistant, AssistantSettings
from .config import CONFIG_FILE, ConfigError, is_valid_port, load_config
from .core.document import Notebook
from .core.files import LabFiles
from .core.kernel import JupyterKernel
from .core.session import LabSession
from .labfile import LabFileError, parse_lab
from .server.access import LOOPBACK
from .server.app import create_app

DEFAULT_PORT = 8765
# Without a configured port, Workspace takes the first free one from DEFAULT_PORT,
# so several participants on a shared host each get their own.
PORTS_TO_TRY = 50


def main() -> None:
    arguments = _parse_arguments()
    lab_path: Path = arguments.lab.resolve()
    if not lab_path.is_file():
        sys.exit(f"No such lab file: {arguments.lab}")

    try:
        config = load_config(Path.home() / CONFIG_FILE)
    except ConfigError as error:
        sys.exit(str(error))

    files = LabFiles(lab_path)
    # Like --port, a Python chosen on the command line wins over the config file.
    python = arguments.python or config.python_path(files.root)
    try:
        session = _open_session(files, python, arguments.authoring)
    except LabFileError as error:
        sys.exit(f"{arguments.lab} is not a valid lab file: {error}")

    port = _choose_port(arguments.port or config.port)
    print(f"\n  AISB Workspace: {files.display_path(lab_path)}\n\n  Open  http://localhost:{port}/\n")
    print("  On a remote machine, forward the port first (VS Code does this for you):")
    print(f"    ssh -N -L {port}:localhost:{port} <host>\n")
    print("  Press Ctrl+C to stop.\n", flush=True)

    assistant = None
    if not arguments.no_assistant:
        assistant = Assistant(session, AssistantSettings(model=arguments.model, effort=arguments.effort))
    # Always the loopback address: Workspace has no login (see server/access.py).
    uvicorn.run(create_app(session, assistant), host=LOOPBACK, port=port, log_level="warning")


def _open_session(files: LabFiles, python_override: str | None, authoring: bool) -> LabSession:
    notebook = Notebook.from_lab(parse_lab(files.read_lab()))
    python = files.python(python_override, notebook.settings.python)
    # Lab code reads `__file__`, which VS Code's interactive window also defines.
    kernel = JupyterKernel(python, cwd=files.folder, startup_code=f"__file__ = {str(files.lab_path)!r}")
    return LabSession(notebook, kernel, files, authoring=authoring)


def _choose_port(chosen: int | None) -> int:
    """The port chosen with --port or the config file, else the first free one from DEFAULT_PORT."""
    if port := chosen:
        # A port someone chose is kept: moving to another would print an address they do not expect.
        if not _is_free(port):
            sys.exit(f"Port {port} is in use, perhaps by another Workspace. Choose another with --port.")
        return port
    for port in range(DEFAULT_PORT, DEFAULT_PORT + PORTS_TO_TRY):
        if _is_free(port):
            return port
    sys.exit(
        f"No free port between {DEFAULT_PORT} and {DEFAULT_PORT + PORTS_TO_TRY - 1}; choose one with --port."
    )


def _port_argument(text: str) -> int:
    if not (text.isdigit() and is_valid_port(int(text))):
        raise argparse.ArgumentTypeError(f"must be a number from 1024 to 65535, not {text!r}")
    return int(text)


def _is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe.bind((LOOPBACK, port))
        except OSError:
            return False
        return True


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aisb-workspace", description="Work through an AI Security Bootcamp lab in the browser."
    )
    parser.add_argument("lab", type=Path, help="the lab file, e.g. 2.2-monitoring/day2_answers.py")
    parser.add_argument(
        "--port",
        type=_port_argument,
        help=f"port to listen on, on this machine only (default: `port` in ~/{CONFIG_FILE}, "
        f"else the first free one from {DEFAULT_PORT})",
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
    return parser.parse_args()


if __name__ == "__main__":
    main()
