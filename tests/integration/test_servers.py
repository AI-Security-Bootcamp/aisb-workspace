"""The assistant's servers, with real tmux and real processes (core/servers.py)."""

import asyncio
import shutil
import subprocess
import sys
import time

import pytest

from aisb_workspace.core.ports import Ports, Server, descendants, is_running
from aisb_workspace.core.servers import ServerFailed, Servers
from aisb_workspace.core.terminal import Terminal, tmux

pytestmark = pytest.mark.skipif(
    shutil.which("tmux") is None or not Servers.supported(), reason="needs tmux and Linux"
)

ROC = Server("answers.py", "roc")
# Listens on a free port it picks, and answers with the headers given.
SERVE = """\
import http.server, sys
class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        for header in sys.argv[2:]:
            self.send_header(*header.split("=", 1))
        self.end_headers()
http.server.HTTPServer((sys.argv[1], 0), Page).serve_forever()
"""


@pytest.fixture
def root(tmp_path, monkeypatch):
    """A repository, and a tmux server of its own, so no real session is touched."""
    monkeypatch.setenv("TMUX_TMPDIR", str(tmp_path))
    folder = tmp_path / "repo"
    folder.mkdir()
    (folder / "serve.py").write_text(SERVE)
    yield folder
    subprocess.run(["tmux", "kill-server"], capture_output=True)


def serve(address: str = "127.0.0.1", *headers: str) -> str:
    return " ".join([f"{sys.executable} serve.py {address}", *(f"'{header}'" for header in headers)])


async def test_a_server_is_found_forwarded_and_stopped(root, tmp_path):
    servers = Servers(root)
    started = await servers.start(ROC, serve(), root)
    assert not started.any_address and not started.unframed

    ports = Ports(tmp_path / "ports.json", servers.processes)
    ports.scan()
    assert [(f.port, f.server) for f in ports.forwards] == [(started.port, ROC)]

    assert servers.stop(ROC) is not None
    ports.scan()
    assert ports.forwards == [] and servers.stop(ROC) is None


async def test_a_command_that_fails_returns_its_output_and_leaves_nothing(root):
    servers = Servers(root)
    with pytest.raises(ServerFailed) as failed:
        await servers.start(ROC, f"{sys.executable} -c 'import nothere'", root)
    assert "ended" in str(failed.value) and "No module named 'nothere'" in failed.value.output
    assert servers.stop(ROC) is None


async def test_a_command_that_never_listens_is_stopped(root):
    servers = Servers(root)
    with pytest.raises(ServerFailed) as failed:
        await servers.start(ROC, "echo waiting; sleep 300", root, limit=0.5)
    assert failed.value.output == "waiting"
    assert servers.processes() == {}


async def test_a_second_start_replaces_only_the_same_labs_server(root):
    servers = Servers(root)
    first = await servers.start(ROC, serve(), root)
    await servers.start(Server("sam_answers.py", "roc"), serve(), root)
    again = await servers.start(ROC, serve(), root)

    assert sorted(server.lab for server in servers.processes().values()) == ["answers.py", "sam_answers.py"]
    assert first.port != again.port


async def test_a_server_runs_in_the_labs_environment(root, tmp_path):
    environment = tmp_path / "venv day2"
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(environment)], check=True)
    with pytest.raises(ServerFailed) as failed:
        await Servers(root).start(ROC, 'echo "python=$(command -v python)"; pwd', root, environment)
    assert failed.value.output.split("\n") == [f"python={environment}/bin/python", str(root)]


@pytest.mark.parametrize(
    ("headers", "unframed"),
    [
        (["X-Frame-Options=DENY"], True),
        (["Content-Security-Policy=default-src 'self'; frame-ancestors 'none'"], True),
        (["Content-Security-Policy=default-src 'self'; frame-ancestors *"], False),
        (["Content-Security-Policy=default-src 'self'"], False),
    ],
)
async def test_a_server_that_forbids_framing_is_noticed(root, headers, unframed):
    assert (await Servers(root).start(ROC, serve("127.0.0.1", *headers), root)).unframed == unframed


async def test_a_server_open_to_other_machines_is_noticed(root):
    assert (await Servers(root).start(ROC, serve("0.0.0.0"), root)).any_address


async def test_servers_and_the_participants_terminal_do_not_touch_each_other(root):
    terminal, servers = Terminal(root), Servers(root)
    terminal.ensure()
    [shell] = terminal.processes()
    await servers.start(ROC, serve(), root)
    await servers.start(Server("answers.py", "other"), serve(), root)
    servers.stop(ROC)
    assert terminal.processes() == [shell]

    terminal.end()
    assert [server.name for server in servers.processes().values()] == ["other"]


async def test_another_instance_has_servers_of_its_own(root):
    default, alice = Servers(root), Servers(root, "alice")
    await default.start(ROC, serve(), root)
    await alice.start(ROC, serve(), root)
    default.end()
    assert default.processes() == {} and list(alice.processes().values()) == [ROC]


async def test_a_server_from_before_tmux_restarted_is_never_mistaken_for_another_window(root):
    """tmux numbers its windows from 0 again: an id from before would name the participant's terminal."""
    servers, terminal = Servers(root), Terminal(root)
    await servers.start(ROC, serve(), root)
    tmux("kill-server")
    time.sleep(0.2)
    terminal.ensure()

    assert servers.stop(ROC) is None and len(terminal.processes()) == 1


async def test_a_server_that_ignores_the_end_of_its_terminal_is_ended_all_the_same(root):
    servers = Servers(root)
    await servers.start(ROC, f"trap '' HUP; {serve()} & wait", root)
    [shell] = servers.processes()
    started = descendants(shell)
    servers.stop(ROC)
    assert len(started) > 1 and not any(is_running(process) for process in started)


async def test_servers_started_at_the_same_time_all_run(root):
    servers = Servers(root)
    names = [Server("answers.py", name) for name in ("a", "b", "c")]
    started = await asyncio.gather(*(servers.start(server, serve(), root) for server in names))
    assert len({each.port for each in started}) == 3
    assert sorted(server.name for server in servers.processes().values()) == ["a", "b", "c"]


async def test_two_starts_of_one_server_leave_one(root):
    servers = Servers(root)
    await asyncio.gather(servers.start(ROC, serve(), root), servers.start(ROC, serve(), root))
    assert list(servers.processes().values()) == [ROC]


async def test_a_cancelled_start_leaves_nothing(root):
    servers = Servers(root)
    start = asyncio.create_task(servers.start(ROC, "sleep 300", root))
    async with asyncio.timeout(5):
        while not servers.processes():
            await asyncio.sleep(0.05)
        start.cancel()
        with pytest.raises(asyncio.CancelledError):
            await start
        while servers.processes():
            await asyncio.sleep(0.05)


async def test_a_server_that_ended_is_cleared_away_without_touching_its_old_process_id(root, monkeypatch):
    servers = Servers(root)
    await servers.start(ROC, serve(), root)
    [shell] = servers.processes()
    for process in descendants(shell):
        subprocess.run(["kill", "-9", str(process)])
    async with asyncio.timeout(5):
        while servers.processes():
            await asyncio.sleep(0.05)

    looked_up = []
    monkeypatch.setattr("aisb_workspace.core.servers.descendants", lambda pid: looked_up.append(pid) or [])
    assert servers.stop(ROC) is not None and servers.stop(ROC) is None
    assert looked_up == [], "another program may have that id by now"


async def test_a_command_tmux_refuses_is_reported(root):
    servers = Servers(root)
    with pytest.raises(ServerFailed, match="too long"):
        await servers.start(ROC, "echo " + "x" * 20_000, root)
    assert servers.stop(ROC) is None


async def test_a_labs_path_need_not_be_ascii_whatever_the_locale(root, monkeypatch):
    monkeypatch.setenv("LC_ALL", "C")
    day = Server("día 2/answers.py", "roc")
    servers = Servers(root)
    await servers.start(day, serve(), root)
    assert list(servers.processes().values()) == [day]
