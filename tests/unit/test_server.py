import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.server.app import create_app
from aisb_workspace.server.auth import WEBSOCKET_FORBIDDEN, load_or_create_token

from .fakes import FakeKernel

TOKEN = "secret-token"
LAB = """\
# %% [markdown]
# Instructions

# %%
print one
"""


@pytest.fixture
def workspace(tmp_path):
    """A running app on a temporary lab, as (client, session)."""
    path = tmp_path / "day1_answers.py"
    path.write_text(LAB)
    (tmp_path / "plot.png").write_bytes(b"png")
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<title>ui</title>")

    async def no_findings(cells):
        return {}

    session = LabSession.open(
        LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0), linter=no_findings
    )
    with TestClient(create_app(session, TOKEN, static_dir=static)) as client:
        yield client, session


def sign_in(client):
    assert client.get(f"/?token={TOKEN}", follow_redirects=False).status_code == 303


def request(socket, op, **fields):
    """Send an operation and return its reply, skipping the events in between."""
    socket.send_json({"op": op, "req": 1, **fields})
    while (message := socket.receive_json())["type"] != "reply":
        pass
    return message


# ---- access ----


def test_pages_and_files_need_the_token(workspace):
    client, _ = workspace

    assert client.get("/").status_code == 401
    assert client.get("/files/plot.png").status_code == 401
    assert client.get("/?token=wrong").status_code == 401


def test_the_link_signs_the_browser_in_and_drops_the_token_from_the_url(workspace):
    client, _ = workspace

    response = client.get(f"/?token={TOKEN}", follow_redirects=False)

    assert (response.status_code, response.headers["location"]) == (303, "/")
    assert "httponly" in response.headers["set-cookie"].lower()
    assert client.get("/").text == "<title>ui</title>"
    assert client.get("/files/plot.png").content == b"png"


def test_websocket_is_refused_without_the_cookie(workspace):
    client, _ = workspace

    # The socket opens and is closed at once: only then does a browser see the close code.
    with client.websocket_connect("/ws") as socket, pytest.raises(WebSocketDisconnect) as refused:
        socket.receive_json()
    assert refused.value.code == WEBSOCKET_FORBIDDEN


def test_websocket_is_refused_from_another_origin(workspace):
    client, _ = workspace
    sign_in(client)

    headers = {"origin": "http://localhost:3000"}
    with (
        client.websocket_connect("/ws", headers=headers) as socket,
        pytest.raises(WebSocketDisconnect) as refused,
    ):
        socket.receive_json()
    assert refused.value.code == WEBSOCKET_FORBIDDEN


def test_websocket_from_the_page_itself_is_accepted(workspace):
    """Every real browser sends an Origin header; the page's own origin must pass."""
    client, _ = workspace
    sign_in(client)

    with client.websocket_connect("/ws", headers={"origin": "http://testserver"}) as socket:
        assert socket.receive_json()["type"] == "init"


def test_a_token_file_with_loose_permissions_is_tightened(tmp_path):
    path = tmp_path / "token"
    path.write_text("existing-token\n")
    path.chmod(0o644)

    assert load_or_create_token(path) == "existing-token"
    assert path.stat().st_mode & 0o077 == 0


def test_token_is_created_once_and_private(tmp_path):
    path = tmp_path / "config" / "token"

    token = load_or_create_token(path)

    assert len(token) >= 24
    assert load_or_create_token(path) == token
    assert path.stat().st_mode & 0o077 == 0


# ---- operations ----


def test_a_new_tab_receives_the_current_state(workspace):
    client, _ = workspace
    sign_in(client)

    with client.websocket_connect("/ws") as socket:
        init = socket.receive_json()

    assert init["type"] == "init"
    assert [cell["id"] for cell in init["cells"]] == ["c01", "c02"]
    assert init["title"] == "day1_answers.py"


def test_an_edit_reaches_other_tabs_with_its_origin(workspace):
    client, _ = workspace
    sign_in(client)

    with client.websocket_connect("/ws") as first, client.websocket_connect("/ws") as second:
        first_tab = first.receive_json()["tab"]
        second.receive_json()
        first.send_json({"op": "set_source", "id": "c02", "source": "print two"})

        event = second.receive_json()

    assert (event["type"], event["source"], event["origin"]) == ("cell_source", "print two", first_tab)


def test_running_a_cell_streams_its_state_and_output(workspace):
    client, session = workspace
    sign_in(client)

    with client.websocket_connect("/ws") as socket:
        socket.receive_json()
        socket.send_json({"op": "run", "ids": ["c02"]})
        events = []
        while not (events and events[-1]["type"] == "cell_run" and events[-1]["run_ok"] is not None):
            events.append(socket.receive_json())

    assert events[-1]["run_ok"] is True
    assert session.notebook.get("c02").outputs[0]["text"] == "one\n"
    assert any(event["type"] == "cell_output" for event in events)


def test_requests_get_replies(workspace):
    client, _ = workspace
    sign_in(client)

    with client.websocket_connect("/ws") as socket:
        socket.receive_json()
        inserted = request(socket, "insert_cell", source="x = 1", after="c02")
        completion = request(socket, "complete", code="pri", cursor=3)

    assert inserted["id"] == "c03"
    assert completion["matches"] == ["print"]


@pytest.mark.parametrize(
    ("op", "fields", "code"),
    [
        ("set_source", {"id": "c99", "source": ""}, "unknown_cell"),
        ("set_source", {"id": "c01", "source": "changed"}, "cell_locked"),
        ("set_form_field", {"id": "c02", "name": "nope", "value": 1}, "invalid_value"),
        ("read_file", {"path": "missing.py"}, "file_unavailable"),
        ("set_source", {}, "bad_request"),
        ("set_source", {"id": "c02", "source": 5}, "bad_request"),
        ("run", {"ids": "c02"}, "bad_request"),
        ("insert_cell", {"cell_type": "table"}, "bad_request"),
        ("fly", {}, "unknown_operation"),
    ],
)
def test_refused_operations_report_an_error_code(workspace, op, fields, code):
    client, _ = workspace
    sign_in(client)

    with client.websocket_connect("/ws") as socket:
        socket.receive_json()
        reply = request(socket, op, **fields)

    assert reply["error"]["code"] == code


def test_a_run_is_refused_when_the_kernel_could_not_start(tmp_path):
    path = tmp_path / "day1_answers.py"
    path.write_text(LAB)
    session = LabSession.open(
        LabFiles(path), FakeKernel(fail_to_start=True), delays=Delays(save=0, lint=0, output=0)
    )
    with TestClient(create_app(session, TOKEN, static_dir=tmp_path)) as client:
        sign_in(client)
        with client.websocket_connect("/ws") as socket:
            socket.receive_json()
            while session.kernel_status != "failed":
                socket.receive_json()
            reply = request(socket, "run", ids=["c02"])

    assert reply["error"]["code"] == "kernel_unavailable"
