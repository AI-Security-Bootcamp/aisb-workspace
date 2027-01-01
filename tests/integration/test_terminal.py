"""The terminal, with real tmux (core/terminal.py)."""

import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from aisb_workspace.core.terminal import Terminal, session_name

pytestmark = pytest.mark.skipif(shutil.which("tmux") is None, reason="needs tmux")


@pytest.fixture
def terminal(tmp_path, monkeypatch):
    """A terminal in a tmux server of its own, so no real session is touched."""
    monkeypatch.setenv("TMUX_TMPDIR", str(tmp_path))
    monkeypatch.setenv("PS1", "$ ")
    root = tmp_path / "repo"
    root.mkdir()
    yield Terminal(root)
    subprocess.run(["tmux", "kill-server"], capture_output=True)


async def shows(terminal: Terminal, text: str, timeout: float = 5) -> str:
    """What the session shows, once it shows `text`."""
    async with asyncio.timeout(timeout):
        while text not in (shown := terminal.capture(200)):
            await asyncio.sleep(0.05)
    return shown


async def test_a_new_session_starts_in_the_labs_python_environment(terminal, tmp_path):
    environment = tmp_path / "venv-day2"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(environment)], check=True)
    terminal.ensure(environment)
    terminal.paste('echo "python=$(command -v python)"', execute=True)

    shown = await shows(terminal, f"python={environment}/bin/python")
    # The activation is run out of sight: the screen is cleared after it.
    assert "activate" not in shown
    assert terminal.environment() == environment
    # A session that runs keeps its environment, whatever a lab opened later runs in.
    terminal.ensure(None)
    assert terminal.environment() == environment
    terminal.end()
    terminal.ensure(None)
    assert terminal.environment() is None


def test_a_run_right_after_the_session_started_in_an_environment_is_not_refused(terminal, tmp_path):
    """Activating the environment must run nothing but the shell itself, or a Run sent meanwhile
    finds that program in the foreground and is refused as busy (seen on a slow CI runner)."""
    environment = tmp_path / "venv"
    (environment / "bin").mkdir(parents=True)
    # As a real activate script does, the environment's programs come first; among them a slow one
    # named like a command the activation might run.
    (environment / "bin" / "activate").write_text(f'PATH="{environment}/bin:$PATH"\n')
    for name in ("clear", "tput"):
        (environment / "bin" / name).write_text("#!/bin/sh\nsleep 2\n")
        (environment / "bin" / name).chmod(0o755)

    terminal.ensure(environment)

    assert terminal.paste("echo ready", execute=True) is None


def test_the_environment_is_recorded_with_commands_every_tmux_has(terminal, tmp_path, monkeypatch):
    """`new-session -e` came in tmux 3.2; Ubuntu 20.04 has 3.0."""
    environment = tmp_path / "venv"
    (environment / "bin").mkdir(parents=True)
    (environment / "bin" / "activate").write_text("")
    calls = []
    run_tmux = terminal._tmux
    monkeypatch.setattr(
        terminal,
        "_tmux",
        lambda *arguments, **options: calls.append(arguments) or run_tmux(*arguments, **options),
    )

    terminal.ensure(environment)

    created = next(arguments for arguments in calls if arguments[0] == "new-session")
    assert "-e" not in created
    assert terminal.environment() == environment


async def test_code_run_in_the_terminal_is_executed_in_the_repository(terminal):
    terminal.paste("echo result-$((40 + 2))\npwd", execute=True)

    shown = await shows(terminal, "result-42")
    assert str(terminal.root) in shown


async def test_pasted_code_waits_to_be_edited(terminal):
    terminal.paste("echo not-yet-$((1 + 1))", execute=False)

    shown = await shows(terminal, "echo not-yet-")
    await asyncio.sleep(0.3)
    assert "not-yet-2" not in terminal.capture(200)
    assert shown


async def test_a_shell_the_terminal_does_not_know_by_name_still_runs_code(terminal, tmp_path, monkeypatch):
    import aisb_workspace.core.terminal as module

    monkeypatch.setattr(module, "_SHELLS", set())  # as for a shell not on the list (nu, xonsh)

    assert terminal.paste("echo known-$((5 + 5))", execute=True) is None
    await shows(terminal, "known-10")


async def test_nothing_is_put_into_a_program_in_the_foreground(terminal):
    terminal.paste("python3 -q", execute=True)
    await shows(terminal, ">>>")

    for execute in (True, False):  # Run and Paste
        # Each newline would run a line in Python: x = 41 there, then 42 printed.
        busy = terminal.paste("x = 41\nprint(x + 1)", execute=execute)

        assert busy is not None and busy.startswith("python3"), busy
    await asyncio.sleep(0.3)
    shown = terminal.capture(200)
    # The output, as a line of its own: the prompt shows the host name, which can contain "42".
    assert "x = 41" not in shown and "42" not in [line.strip() for line in shown.splitlines()], shown


async def test_an_escape_sequence_in_pasted_code_cannot_run_it(terminal, tmp_path):
    # ESC [201~ would end the bracketed paste early, and the newline would then run the line.
    marker = tmp_path / "ran"
    terminal.paste(f"echo first\x1b[201~\ntouch {marker}\necho last", execute=False)

    await shows(terminal, "echo first")
    await asyncio.sleep(0.3)
    assert not marker.exists(), "Paste must leave the lines at the prompt"


async def test_resizing_the_panel_resizes_the_session(terminal):
    def size() -> str:
        window = "#{window_width}x#{window_height}"
        return terminal._tmux("display-message", "-p", "-t", terminal._pane, window).stdout.strip()

    client = terminal.attach(100, 30, lambda data: None, lambda: None)
    async with asyncio.timeout(5):
        while size() != "100x30":
            await asyncio.sleep(0.05)

    client.resize(150, 40)

    async with asyncio.timeout(5):
        while size() != "150x40":
            await asyncio.sleep(0.05)
    client.close()


async def test_a_terminal_scrolled_back_still_runs_code(terminal):
    terminal.ensure()
    terminal._tmux("copy-mode", "-t", terminal._pane, check=True)

    assert terminal.paste("echo after-scrolling-$((2 + 2))", execute=True) is None
    await shows(terminal, "after-scrolling-4")


def test_runs_at_the_same_moment_share_one_session(terminal):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: terminal.ensure(), range(8)))  # none raises

    assert terminal._tmux("has-session", "-t", terminal._target).returncode == 0


async def test_a_browser_attaches_types_and_detaches_without_ending_the_session(terminal):
    received: list[bytes] = []
    exited = asyncio.Event()
    client = terminal.attach(80, 24, received.append, exited.set)

    client.write(b"echo typed-$((2 * 3))\r")
    await shows(terminal, "typed-6")
    async with asyncio.timeout(5):
        while b"typed-6" not in b"".join(received):
            await asyncio.sleep(0.05)

    client.close()
    terminal.paste("echo still-here", execute=True)
    await shows(terminal, "still-here")  # the session outlived the client


async def test_ending_the_session_ends_attached_clients(terminal):
    exited = asyncio.Event()
    terminal.attach(80, 24, lambda data: None, exited.set)

    terminal.end()

    await asyncio.wait_for(exited.wait(), 5)
    assert terminal.capture(200) == ""


def test_each_repository_has_its_own_session():
    home = Path.home()
    assert session_name(home / "aisb") == "workspace-aisb"
    assert session_name(home / "user3" / "aisb") == "workspace-user3-aisb"
    # Outside the home directory, the whole path: two folders named alike stay apart.
    assert session_name(Path("/srv/labs.v2")) == "workspace-srv-labs-v2"
    assert session_name(Path("/workspace/aisb")) != session_name(Path("/data/aisb"))


def test_each_instance_has_its_own_session():
    home = Path.home()
    assert session_name(home / "aisb", "alice") == "workspace-aisb@alice"
    assert session_name(home / "aisb", "") == "workspace-aisb", "the default keeps the name it always had"
    # No checkout's default session can be taken for another's named one.
    assert session_name(home / "aisb-alice") != session_name(home / "aisb", "alice")


# ---- through the server ----


def test_the_page_runs_code_and_watches_it_in_the_terminal(terminal):
    from starlette.testclient import TestClient

    from aisb_workspace.server.app import create_app
    from aisb_workspace.server.workspace import Workspace

    def no_labs(path):
        raise AssertionError("no lab is opened here")

    workspace = Workspace(terminal.root, no_labs)
    workspace.terminal = terminal
    with (
        TestClient(
            create_app(workspace, static_dir=terminal.root), base_url="http://localhost:8765"
        ) as client,
        client.websocket_connect("ws://localhost:8765/terminal?cols=100&rows=30") as panel,
    ):
        # No lab is open, so the session started in no Python environment of Workspace's choosing.
        assert panel.receive_json() == {"type": "ready", "session": terminal.session, "environment": ""}
        with client.websocket_connect("ws://localhost:8765/ws") as page:
            page.send_json({"op": "terminal_run", "code": "echo from-the-page-$((5 * 5))", "req": 1})
            while page.receive_json()["type"] != "reply":
                pass
        panel.send_json({"type": "input", "data": "echo typed-in-the-panel\r"})
        seen = b""
        while b"from-the-page-25" not in seen or b"typed-in-the-panel" not in seen:
            message = panel.receive()
            seen += message.get("bytes") or b""


# ---- servers started in the terminal are forwarded (core/ports.py) ----


def free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def test_a_server_started_in_the_terminal_is_found_and_one_started_elsewhere_is_not(terminal, tmp_path):
    import sys

    from aisb_workspace.core.ports import Forward, Ports

    ports = Ports(tmp_path / "ports.json", lambda: dict.fromkeys(terminal.processes()))
    inside, outside = free_port(), free_port()
    terminal.ensure()
    terminal.paste(f"{sys.executable} -m http.server {inside} --bind 127.0.0.1", execute=True)
    elsewhere = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(outside), "--bind", "127.0.0.1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(10):
            while not ports.forwards:
                await asyncio.sleep(0.1)
                ports.scan()
        await asyncio.sleep(0.3)
        ports.scan()  # by now the server started elsewhere listens too
        label = f"{Path(sys.executable).name} -m http.server {inside} --bind 127.0.0.1"
        assert ports.forwards == [Forward(inside, label, added=False, listening=True)]
    finally:
        elsewhere.terminate()
        elsewhere.wait()


async def test_servers_of_a_workspace_started_in_the_terminal_are_not_the_participants(terminal, tmp_path):
    """A copy's Workspace run with --foreground there: its port and its kernels' are its own."""
    import sys

    from aisb_workspace.core.ports import Ports

    # Stands in for Workspace: a program named aisb-workspace that listens, with a child that listens.
    workspace = tmp_path / "bin" / "aisb-workspace"
    workspace.parent.mkdir()
    own, kernels = free_port(), free_port()
    workspace.write_text(
        f"#!{sys.executable}\n"
        "import socket, subprocess, sys, time\n"
        f"server = ['-m', 'http.server', '{kernels}', '--bind', '127.0.0.1']\n"
        "kernel = subprocess.Popen([sys.executable, *server])\n"
        f"own = socket.create_server(('127.0.0.1', {own}))\n"
        "time.sleep(60)\n"
    )
    workspace.chmod(0o755)
    ports = Ports(tmp_path / "ports.json", lambda: dict.fromkeys(terminal.processes()))
    terminal.ensure()
    terminal.paste(str(workspace), execute=True)
    try:
        async with asyncio.timeout(10):
            while not {own, kernels} <= {listener.port for listener in ports._find_listeners()}:
                await asyncio.sleep(0.1)
        ports.scan()
        assert ports.forwards == []
    finally:
        terminal.end()
