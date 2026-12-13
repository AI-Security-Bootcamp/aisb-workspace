"""The whole program, started as a participant would start it."""

import asyncio
import json
import os
import re
import sys

import httpx
import websockets

LAB = "# %%\nimport os\nprint('ran in', os.path.basename(os.getcwd()))\n"


async def test_started_from_the_command_line_a_lab_can_be_run_in_the_browser(tmp_path):
    lab = tmp_path / "day1_answers.py"
    lab.write_text(LAB)
    environment = {**os.environ, "HOME": str(tmp_path), "PYTHONUNBUFFERED": "1"}
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "aisb_workspace.cli", str(lab), "--python", sys.executable,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=environment,
    )  # fmt: skip
    try:
        async with asyncio.timeout(60):
            link = await _printed_link(process)
            port = re.search(r":(\d+)/", link).group(1)

            async with httpx.AsyncClient() as http:
                await _wait_until_listening(http, f"http://localhost:{port}/")
                assert (await http.get(f"http://localhost:{port}/")).status_code == 401
                signed_in = await http.get(link)
                assert signed_in.status_code == 303
                cookie = signed_in.headers["set-cookie"].split(";")[0]

            async with websockets.connect(
                f"ws://localhost:{port}/ws", additional_headers={"Cookie": cookie}
            ) as ws:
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
        process.terminate()
        await process.wait()


async def _printed_link(process) -> str:
    while True:
        line = (await process.stdout.readline()).decode()
        assert line, "Workspace exited before printing its link"
        if match := re.search(r"http://localhost:\d+/\?token=\S+", line):
            return match.group(0)


async def _wait_until_listening(http: httpx.AsyncClient, url: str) -> None:
    while True:
        try:
            await http.get(url)
            return
        except httpx.ConnectError:
            await asyncio.sleep(0.05)
