"""Workspace in the background: started, found again, listed and stopped, as a participant would."""

import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import websockets

LAB = "# %%\nprint('ran')\n"


def checkout(tmp_path: Path, name: str = "aisb") -> Path:
    root = tmp_path / name
    (root / ".git").mkdir(parents=True)
    (root / "day1_workspace.py").write_text(LAB)
    return root


def environment(tmp_path: Path) -> dict[str, str]:
    # A home of its own: the instances' records and logs go to its state folder.
    return {
        **os.environ,
        "HOME": str(tmp_path),
        "XDG_STATE_HOME": str(tmp_path / "state"),
        "PYTHONUNBUFFERED": "1",
    }


def workspace(root: Path, tmp_path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, "-m", "aisb_workspace.cli", *arguments]
    return subprocess.run(
        command, cwd=root, env=environment(tmp_path), capture_output=True, text=True, timeout=90
    )


def start(root: Path, tmp_path: Path, *arguments: str) -> str:
    done = workspace(
        root, tmp_path, "day1_workspace.py", "--python", sys.executable, "--no-assistant", *arguments
    )
    assert done.returncode == 0, done.stdout + done.stderr
    match = re.search(r"http://localhost:(\d+)/", done.stdout)
    assert match, done.stdout
    return match.group(0)


def identity(address: str) -> dict | None:
    try:
        return httpx.get(f"{address}.aisb-workspace/instance", timeout=2).json()
    except httpx.HTTPError:
        return None


def children(pid: int) -> list[int]:
    found = []
    for task in Path(f"/proc/{pid}/task").iterdir():
        found += [int(child) for child in (task / "children").read_text().split()]
    return found


def alive(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] != "Z"
    except OSError:
        return False


async def run_and_edit(address: str) -> None:
    """Run the lab's cell (so Python is up) and change its source, as a participant would."""
    async with websockets.connect(f"{address.replace('http', 'ws')}ws") as ws:
        init = json.loads(await ws.recv())
        cell = init["cells"][0]["id"]
        await ws.send(json.dumps({"op": "run", "ids": [cell], "req": 1}))
        while (event := json.loads(await ws.recv()))["type"] != "cell_run" or event["run_ok"] is None:
            pass
        await ws.send(json.dumps({"op": "set_source", "id": cell, "source": "print('edited')", "req": 2}))
        while (event := json.loads(await ws.recv()))["type"] != "reply" or event.get("req") != 2:
            pass


def test_workspace_runs_in_the_background_and_is_found_again(tmp_path):
    root = checkout(tmp_path)
    try:
        address = start(root, tmp_path)
        # The command has returned: the server is not its child any more, and still answers.
        first = identity(address)
        assert first and first["checkout"] == str(root.resolve()) and first["lab"] == "day1_workspace.py"

        again = workspace(root, tmp_path, "day1_workspace.py")
        assert again.returncode == 0 and address in again.stdout and "Already running" in again.stdout
        assert identity(address)["pid"] == first["pid"], "no second Workspace"

        listed = workspace(root, tmp_path, "list").stdout
        assert "(main)" in listed and address in listed and "running" in listed
    finally:
        workspace(root, tmp_path, "stop")


def test_stop_saves_the_lab_leaves_no_python_behind_and_keeps_the_address(tmp_path):
    root = checkout(tmp_path)
    try:
        address = start(root, tmp_path)
        asyncio.run(run_and_edit(address))
        server = identity(address)["pid"]
        kernels = children(server)
        assert kernels, "the lab's Python runs as the server's child"

        stopped = workspace(root, tmp_path, "stop")

        assert stopped.returncode == 0 and "stopped" in stopped.stdout, stopped.stdout + stopped.stderr
        assert identity(address) is None
        deadline = time.monotonic() + 10
        while any(alive(pid) for pid in [server, *kernels]) and time.monotonic() < deadline:
            time.sleep(0.1)
        assert not any(alive(pid) for pid in [server, *kernels]), "no server or kernel left running"
        assert "print('edited')" in (root / "day1_workspace.py").read_text(), "the lab was saved"
        assert "stopped" in workspace(root, tmp_path, "list").stdout, "the record stays"

        assert start(root, tmp_path) == address, "started again, at the same address"
    finally:
        workspace(root, tmp_path, "stop")


def test_two_starts_at_the_same_moment_give_one_workspace(tmp_path):
    root = checkout(tmp_path)
    command = [sys.executable, "-m", "aisb_workspace.cli", "day1_workspace.py", "--no-assistant"]
    try:
        both = [
            subprocess.Popen(command, cwd=root, env=environment(tmp_path), stdout=subprocess.PIPE, text=True)
            for _ in range(2)
        ]
        outputs = [process.communicate(timeout=90)[0] for process in both]

        assert [process.returncode for process in both] == [0, 0], outputs
        addresses = {re.search(r"http://localhost:\d+/", output).group(0) for output in outputs}
        assert len(addresses) == 1, outputs
        assert identity(addresses.pop()) is not None
    finally:
        workspace(root, tmp_path, "stop")


def test_a_named_workspace_is_a_second_one_with_an_address_of_its_own(tmp_path):
    root = checkout(tmp_path)
    (root / "day2_workspace.py").write_text(LAB)
    try:
        main = start(root, tmp_path)
        done = workspace(root, tmp_path, "day2_workspace.py", "--name", "alice", "--no-assistant")
        assert done.returncode == 0, done.stdout + done.stderr
        alice = re.search(r"http://localhost:\d+/", done.stdout).group(0)

        assert alice != main and identity(alice)["name"] == "alice"
        refused = workspace(root, tmp_path, "day1_workspace.py", "--name", "bob", "--no-assistant")
        assert refused.returncode != 0 and "open in this checkout's main Workspace" in refused.stderr
    finally:
        for name in ("alice", ""):
            workspace(root, tmp_path, "stop", *([name] if name else []))


ENDLESS_SERVER = """
import sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
class Endless(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        while True:  # a response that never ends, like server-sent events
            self.wfile.write(b"data: tick\\n\\n")
            self.wfile.flush()
            time.sleep(0.2)
HTTPServer(("127.0.0.1", int(sys.argv[1])), Endless).serve_forever()
"""


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def forward(address: str, port: int) -> None:
    async with websockets.connect(f"{address.replace('http', 'ws')}ws") as ws:
        await ws.recv()
        await ws.send(json.dumps({"op": "add_port", "port": port, "req": 1}))
        while (event := json.loads(await ws.recv()))["type"] != "reply":
            pass
        assert "error" not in event, event


def test_stop_waits_for_the_server_even_while_a_relayed_response_never_ends(tmp_path):
    root = checkout(tmp_path)
    lab_port = free_port()
    lab_server = subprocess.Popen([sys.executable, "-c", ENDLESS_SERVER, str(lab_port)])
    try:
        address = start(root, tmp_path)
        asyncio.run(run_and_edit(address))
        asyncio.run(forward(address, lab_port))
        server = identity(address)["pid"]
        kernels = children(server)
        workspace_port = int(address.rsplit(":", 1)[1].strip("/"))

        # A browser tab on the relayed server: the response streams until the tab goes away.
        def hold() -> None:
            try:
                with socket.create_connection(("127.0.0.1", workspace_port)) as held:
                    held.sendall(
                        f"GET / HTTP/1.1\r\nHost: {lab_port}.localhost:{workspace_port}\r\n\r\n".encode()
                    )
                    while held.recv(4096):
                        pass
            except OSError:
                pass

        threading.Thread(target=hold, daemon=True).start()
        time.sleep(1)

        stopped = workspace(root, tmp_path, "stop")

        assert stopped.returncode == 0, stopped.stdout + stopped.stderr
        assert not any(alive(pid) for pid in [server, *kernels]), "said stopped while still running"
        assert "print('edited')" in (root / "day1_workspace.py").read_text(), "said saved before saving"
    finally:
        lab_server.kill()
        workspace(root, tmp_path, "stop")
