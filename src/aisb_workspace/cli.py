"""The `aisb-workspace` command: open one lab file in the browser."""

import argparse
import socket
import sys
from pathlib import Path

import uvicorn

from .assistant.agent import Assistant, AssistantSettings
from .core.document import Notebook
from .core.files import LabFiles
from .core.kernel import JupyterKernel
from .core.session import LabSession
from .labfile import LabFileError, parse_lab
from .server.app import create_app
from .server.auth import TOKEN_PARAMETER, load_or_create_token

DEFAULT_PORT = 8765
# On a shared host several participants run Workspace; each takes the next free port.
PORTS_TO_TRY = 50


def main() -> None:
    arguments = _parse_arguments()
    lab_path: Path = arguments.lab.resolve()
    if not lab_path.is_file():
        sys.exit(f"No such lab file: {arguments.lab}")

    files = LabFiles(lab_path)
    try:
        session = _open_session(files, arguments.python, arguments.authoring)
    except LabFileError as error:
        sys.exit(f"{arguments.lab} is not a valid lab file: {error}")

    token = load_or_create_token()
    port = arguments.port or _free_port(arguments.host, DEFAULT_PORT)
    link = f"http://localhost:{port}/?{TOKEN_PARAMETER}={token}"
    print(f"\n  AISB Workspace: {files.display_path(lab_path)}\n\n  Open  {link}\n")
    if arguments.host not in ("127.0.0.1", "localhost", "::1"):
        print(f"  Listening on {arguments.host}: anyone who reaches this port with the link can run code.\n")
    print("  On a remote machine, forward the port first (VS Code does this for you):")
    print(f"    ssh -N -L {port}:localhost:{port} <host>\n")
    print("  Press Ctrl+C to stop.\n", flush=True)

    assistant = None
    if not arguments.no_assistant:
        assistant = Assistant(session, AssistantSettings(model=arguments.model, effort=arguments.effort))
    uvicorn.run(create_app(session, token, assistant), host=arguments.host, port=port, log_level="warning")


def _open_session(files: LabFiles, python_override: str | None, authoring: bool) -> LabSession:
    notebook = Notebook.from_lab(parse_lab(files.read_lab()))
    python = files.python(python_override, notebook.settings.python)
    # Lab code reads `__file__`, which VS Code's interactive window also defines.
    kernel = JupyterKernel(python, cwd=files.folder, startup_code=f"__file__ = {str(files.lab_path)!r}")
    return LabSession(notebook, kernel, files, authoring=authoring)


def _free_port(host: str, first: int) -> int:
    for port in range(first, first + PORTS_TO_TRY):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind((host, port))
            except OSError:
                continue
            return port
    sys.exit(f"No free port between {first} and {first + PORTS_TO_TRY - 1}; pass --port.")


def _parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="aisb-workspace", description="Work through an AI Security Bootcamp lab in the browser."
    )
    parser.add_argument("lab", type=Path, help="the lab file, e.g. 2.2-monitoring/day2_answers.py")
    parser.add_argument(
        "--port", type=int, help=f"port to listen on (default: the first free from {DEFAULT_PORT})"
    )
    parser.add_argument(
        "--host", default="127.0.0.1", help="address to listen on (default: this machine only)"
    )
    parser.add_argument(
        "--python", help="Python interpreter that runs the lab's code (default: see the docs)"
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
