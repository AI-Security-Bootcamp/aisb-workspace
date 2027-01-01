"""Opening forwarded ports through Workspace (server/proxy.py), relaying to a real server on this machine."""

import socket
import threading
import time

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse, StreamingResponse
from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient
from starlette.websockets import WebSocket, WebSocketDisconnect

from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import Workspace

WORKSPACE = "http://localhost:8765"


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def lab_server(port: int) -> Starlette:
    """A server a lab might start: it reports what it was sent, redirects, streams, and echoes."""

    async def report(request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "path": request.url.path,
                "query": request.url.query,
                "host": request.headers.get("host"),
                "origin": request.headers.get("origin"),
                "body": (await request.body()).decode(),
            }
        )

    async def redirect(request: Request) -> RedirectResponse:
        return RedirectResponse(f"http://localhost:{port}/landed?from=redirect", status_code=302)

    async def stream(request: Request) -> StreamingResponse:
        async def parts():
            for part in ("one ", "two ", "three"):
                yield part

        return StreamingResponse(parts(), media_type="text/plain")

    async def echo(websocket: WebSocket) -> None:
        await websocket.accept(
            subprotocol="echo.v1" if "echo.v1" in websocket.scope["subprotocols"] else None
        )
        await websocket.send_json(
            {
                "origin": websocket.headers.get("origin"),
                "host": websocket.headers.get("host"),
                "protocols": websocket.headers.getlist("sec-websocket-protocol"),
            }
        )
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    return
                if message.get("text") is not None:
                    await websocket.send_text("echo: " + message["text"])
                else:
                    await websocket.send_bytes(message["bytes"][::-1])
        except WebSocketDisconnect:
            pass

    return Starlette(
        routes=[
            Route("/redirect", redirect),
            Route("/stream", stream),
            Route("/{rest:path}", report, methods=["GET", "POST"]),
            WebSocketRoute("/echo", echo),
        ]
    )


@pytest.fixture
def lab_port():
    """The port of a server running on this machine, as `inspect view` would."""
    port = free_port()
    server = uvicorn.Server(
        uvicorn.Config(lab_server(port), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the lab's server did not start"
        time.sleep(0.02)
    yield port
    server.should_exit = True
    thread.join(5)


@pytest.fixture
def workspace(tmp_path):
    def no_labs(path):
        raise AssertionError("no lab is opened here")

    return Workspace(tmp_path, no_labs, port=8765)


@pytest.fixture
def client(workspace):
    with TestClient(create_app(workspace, static_dir=workspace.root), base_url=WORKSPACE) as client:
        yield client


def relayed(port: int) -> str:
    return f"http://{port}.localhost:8765"


def test_a_relayed_server_keeps_its_own_framing_rules(workspace, client, lab_port):
    """Workspace's frame-ancestors header is for its own pages only."""
    workspace.ports.add(lab_port)
    headers = client.get(f"{relayed(lab_port)}/").headers
    assert "x-frame-options" not in headers and "content-security-policy" not in headers


def test_a_forwarded_port_is_relayed_as_if_opened_on_the_machine(workspace, client, lab_port):
    workspace.ports.add(lab_port)
    origin = relayed(lab_port)

    answer = client.post(f"{origin}/api/logs?dir=x%20y", content="sent", headers={"Origin": origin})

    assert answer.status_code == 200
    assert answer.json() == {
        "path": "/api/logs",
        "query": "dir=x%20y",
        "host": f"localhost:{lab_port}",
        "origin": f"http://localhost:{lab_port}",  # its own page, translated
        "body": "sent",
    }


def test_another_sites_origin_is_passed_on_unchanged(workspace, client, lab_port):
    workspace.ports.add(lab_port)
    answer = client.get(f"{relayed(lab_port)}/", headers={"Origin": "https://evil.example"})
    assert answer.json()["origin"] == "https://evil.example"


def test_redirects_and_streamed_answers_come_back_relayed(workspace, client, lab_port):
    workspace.ports.add(lab_port)

    redirect = client.get(f"{relayed(lab_port)}/redirect", follow_redirects=False)
    assert redirect.headers["location"] == f"{relayed(lab_port)}/landed?from=redirect"

    assert client.get(f"{relayed(lab_port)}/stream").text == "one two three"


def test_a_port_not_in_the_list_is_not_relayed(client, lab_port):
    answer = client.get(f"{relayed(lab_port)}/")
    assert answer.status_code == 404
    assert f"Port {lab_port} is not forwarded" in answer.text
    assert 'href="http://localhost:8765/"' in answer.text, "it links back to Workspace"


def test_a_forwarded_port_nothing_listens_on_says_so_and_tries_again(workspace, client):
    port = free_port()
    workspace.ports.add(port)
    answer = client.get(f"{relayed(port)}/")
    assert answer.status_code == 502
    assert f"Nothing is listening on port {port}" in answer.text
    assert 'http-equiv="refresh"' in answer.text


def test_websockets_are_relayed_both_ways(workspace, client, lab_port):
    workspace.ports.add(lab_port)
    origin = relayed(lab_port)
    url = f"ws://{lab_port}.localhost:8765/echo"

    with client.websocket_connect(url, subprotocols=["echo.v1"], headers={"Origin": origin}) as socket_:
        assert socket_.accepted_subprotocol == "echo.v1"
        assert socket_.receive_json() == {
            "origin": f"http://localhost:{lab_port}",
            "host": f"localhost:{lab_port}",
            "protocols": ["echo.v1"],  # asked for once
        }
        socket_.send_text("hello")
        assert socket_.receive_text() == "echo: hello"
        socket_.send_bytes(b"abc")
        assert socket_.receive_bytes() == b"cba"


def test_a_relayed_page_cannot_drive_workspace(workspace, client, lab_port):
    """The relayed page is another origin: Workspace's own WebSocket refuses it."""
    workspace.ports.add(lab_port)
    with client.websocket_connect(
        f"{WORKSPACE.replace('http', 'ws')}/ws", headers={"Origin": relayed(lab_port)}
    ) as page:
        assert page.receive()["code"] == 4403


@pytest.mark.parametrize(
    "host", ["evil.localhost:8765", "70000.localhost:8765", "7575.localhost.evil.example"]
)
def test_other_names_are_refused(client, host):
    assert client.get("/", headers={"Host": host}).status_code == 403


def test_workspace_itself_is_not_relayed(client):
    assert client.get(f"{relayed(8765)}/").status_code == 404


def test_the_page_lists_the_forwarded_ports_and_edits_the_list(workspace, client, lab_port):
    with client.websocket_connect("ws://localhost:8765/ws") as page:

        def next_ports() -> list[dict]:
            while (event := page.receive_json())["type"] != "ports":
                pass
            return event["forwards"]

        assert next_ports() == []
        page.send_json({"op": "add_port", "port": lab_port, "req": 1})
        [forward] = next_ports()
        assert (forward["port"], forward["added"], forward["listening"]) == (lab_port, True, False)
        page.send_json({"op": "add_port", "port": 0, "req": 2})
        while (reply := page.receive_json())["type"] != "reply" or reply["req"] != 2:
            pass
        assert reply["error"]["code"] == "invalid_port"
        page.send_json({"op": "remove_port", "port": lab_port, "req": 3})
        assert next_ports() == []
