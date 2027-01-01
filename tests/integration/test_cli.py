"""The whole program, started as a participant would start it."""

import asyncio
import json
import os
import re
import socket
import sys

import httpx
import websockets

LAB = "# %%\nimport os\nprint('ran in', os.path.basename(os.getcwd()))\n"


async def test_started_from_the_command_line_a_lab_can_be_run_in_the_browser(tmp_path):
    lab = tmp_path / "day1_workspace.py"
    lab.write_text(LAB)
    environment = {**os.environ, "HOME": str(tmp_path), "PYTHONUNBUFFERED": "1"}
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "aisb_workspace.cli", "--foreground", str(lab), "--python", sys.executable,
        "--port", str(_free_port()),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=environment,
    )  # fmt: skip
    try:
        async with asyncio.timeout(60):
            address = await _printed_address(process)

            async with httpx.AsyncClient() as http:
                await _wait_until_listening(http, address)
                assert (await http.get(address)).status_code == 200

            async with websockets.connect(f"{address.replace('http', 'ws')}ws") as ws:
                init = json.loads(await ws.recv())
                assert [cell["id"] for cell in init["cells"]] == ["c01"]
                await ws.send(json.dumps({"op": "run", "ids": ["c01"]}))
                text = ""
                while True:
                    event = json.loads(await ws.recv())
                    if event["type"] == "cell_output":
                        text += "".join(c.get("output", {}).get("text", "") for c in event["changes"])
                    if event["type"] == "cell_run" and event["run_ok"] is not None:
                        break

        assert event["run_ok"] is True
        assert text == f"ran in {tmp_path.name}\n"
    finally:
        await _stop(process)


async def test_started_without_a_lab_one_can_be_opened_from_the_page(tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "1.1-intro").mkdir()
    (tmp_path / "1.1-intro" / "day1_workspace.py").write_text(LAB)
    environment = {**os.environ, "HOME": str(tmp_path), "PYTHONUNBUFFERED": "1"}
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "aisb_workspace.cli", "--foreground", "--python", sys.executable,
        "--port", str(_free_port()),
        cwd=tmp_path, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=environment,
    )  # fmt: skip
    try:
        async with asyncio.timeout(60):
            address = await _printed_address(process)
            async with httpx.AsyncClient() as http:
                await _wait_until_listening(http, address)

            async with websockets.connect(f"{address.replace('http', 'ws')}ws") as ws:
                assert json.loads(await ws.recv())["type"] == "no_lab"
                await ws.send(json.dumps({"op": "list_labs", "req": 1}))
                while (reply := json.loads(await ws.recv()))["type"] != "reply":
                    pass  # who is connected, announced on joining
                labs = reply["labs"]
                assert [lab["path"] for lab in labs] == ["1.1-intro/day1_workspace.py"]

                await ws.send(json.dumps({"op": "open_lab", "path": "1.1-intro/day1_workspace.py"}))
                while (event := json.loads(await ws.recv()))["type"] != "init":
                    pass
                await ws.send(json.dumps({"op": "run", "ids": [event["cells"][0]["id"]]}))
                text = ""
                while (event := json.loads(await ws.recv()))["type"] != "cell_run" or event["run_ok"] is None:
                    if event["type"] == "cell_output":
                        text += "".join(c.get("output", {}).get("text", "") for c in event["changes"])

        assert event["run_ok"] is True
        assert text == "ran in 1.1-intro\n"
    finally:
        await _stop(process)


def _free_port() -> int:
    """A port no other test's Workspace takes: they run in parallel, and would all try 8765 first."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


async def _stop(process) -> None:
    """Stop Workspace; if it has not exited after a while, kill it, so a test never hangs here."""
    process.terminate()
    try:
        await asyncio.wait_for(process.wait(), 10)
    except TimeoutError:
        process.kill()
        await process.wait()


async def _printed_address(process) -> str:
    while True:
        line = (await process.stdout.readline()).decode()
        assert line, "Workspace exited before printing its address"
        if match := re.search(r"http://localhost:\d+/", line):
            return match.group(0)


async def _wait_until_listening(http: httpx.AsyncClient, url: str) -> None:
    while True:
        try:
            await http.get(url)
            return
        except httpx.ConnectError:
            await asyncio.sleep(0.05)
