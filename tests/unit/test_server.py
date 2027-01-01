import asyncio

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.server.access import WEBSOCKET_FORBIDDEN
from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import OpenLab, Workspace

from .fakes import FakeKernel

# The address a participant's browser uses.
ADDRESS = "http://localhost:8765"
# The test client opens sockets at its own host name unless given a full URL.
SOCKET = "ws://localhost:8765/ws"
LAB = """\
# %% [markdown]
# Instructions

# %%
print one
"""


@pytest.fixture
def workspace(tmp_path):
    """A running app on a temporary lab, as (client, session)."""
    path = tmp_path / "day1_workspace.py"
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
    with TestClient(serve(session, static), base_url=ADDRESS) as client:
        yield client, session


def serve(session, static_dir):
    """The app for one open lab, which is the only one it can open."""

    def no_other_lab(path):
        raise AssertionError("no other lab should be opened")

    workspace = Workspace(session.files.root, no_other_lab, OpenLab(session, assistant=None))
    return create_app(workspace, static_dir=static_dir)


def request(socket, op, **fields):
    """Send an operation and return its reply, skipping the events in between."""
    socket.send_json({"op": op, "req": 1, **fields})
    while (message := socket.receive_json())["type"] != "reply":
        pass
    return message


# ---- access ----


def test_pages_and_files_are_served_to_this_machine(workspace):
    client, _ = workspace

    assert client.get("/").text == "<title>ui</title>"
    assert client.get("/files/plot.png").content == b"png"
    for name in ("127.0.0.1:8765", "127.0.0.2:8765", "[::1]:8765", "localhost", "LOCALHOST:8765"):
        assert client.get("/", headers={"host": name}).status_code == 200, name


def test_workspace_is_never_shown_in_another_pages_frame(workspace):
    """A relayed page, or any site, could otherwise lure clicks and keystrokes into Workspace."""
    client, _ = workspace

    for path in ("/", "/files/plot.png"):
        response = client.get(path)
        policies = ", ".join(response.headers.get_list("content-security-policy")).split(", ")
        # Workspace itself, and VS Code's "Preview in Editor": schemes no site can have.
        assert "frame-ancestors 'self' vscode-webview: vscode-file:" in policies, path
        assert response.headers["x-frame-options"] == "SAMEORIGIN", path


@pytest.mark.parametrize(
    ("name", "content", "sandboxed"),
    [
        ("report.html", "<script>new WebSocket('ws://localhost:8765/ws')</script>", True),
        ("plot.svg", "<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>", True),
        ("data.xml", "<a/>", True),
        # XML types a browser may render as a page, with script (Firefox and MathML, say).
        ("formula.mml", "<math xmlns='http://www.w3.org/1998/Math/MathML'/>", True),
        ("style.xsl", "<xsl:stylesheet/>", True),
        ("figure.png", "png", True),
        ("notes.txt", "text", True),
        ("paper.pdf", "%PDF-1.4", False),  # Chrome shows no PDF in a sandboxed page
    ],
)
def test_files_next_to_the_lab_get_an_origin_of_their_own_except_pdfs(workspace, name, content, sandboxed):
    """Lab output (model-written HTML, SVG) opened from /files must not run as Workspace."""
    client, session = workspace
    (session.files.folder / name).write_text(content)

    headers = client.get(f"/files/{name}").headers

    assert headers["x-content-type-options"] == "nosniff"
    policies = headers.get_list("content-security-policy")
    assert any(policy.startswith("sandbox allow-scripts") for policy in policies) == sandboxed
    assert "allow-same-origin" not in " ".join(policies)


@pytest.mark.parametrize(("instance", "file"), [("", "ports.json"), ("alice", "ports-alice.json")])
def test_each_instance_keeps_its_own_forwarded_ports(tmp_path, instance, file):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))
    workspace = Workspace(tmp_path, lambda path: None, OpenLab(session, assistant=None), instance=instance)

    workspace.ports.add(7575)

    assert (tmp_path / ".aisb-workspace" / file).is_file()
    assert workspace.terminal.session.endswith("@alice" if instance else "")


def test_the_page_can_ask_whether_this_browser_opens_port_addresses(workspace):
    client, _ = workspace

    answer = client.get("http://8765.localhost:8765/.aisb-workspace-check")
    assert (answer.status_code, answer.content) == (204, b""), "empty, so a working browser logs nothing"
    assert client.get("http://8765.localhost:8765/").status_code == 404  # nothing else is relayed


def test_requests_addressed_to_another_name_are_refused(workspace):
    """A DNS-rebinding page reaches 127.0.0.1 under its own domain name."""
    client, _ = workspace

    for name in ("attacker.example:8765", "localhost.attacker.example", "10.0.0.5:8765", "[::1", ""):
        assert client.get("/files/plot.png", headers={"host": name}).status_code == 403, name

    headers = {"origin": "http://attacker.example:8765"}
    with (
        client.websocket_connect("ws://attacker.example:8765/ws", headers=headers) as socket,
        pytest.raises(WebSocketDisconnect) as refused,
    ):
        socket.receive_json()
    assert refused.value.code == WEBSOCKET_FORBIDDEN


def test_websocket_is_refused_from_another_origin(workspace):
    client, _ = workspace

    for origin in ("http://localhost:3000", "https://attacker.example"):
        with (
            client.websocket_connect(SOCKET, headers={"origin": origin}) as socket,
            pytest.raises(WebSocketDisconnect) as refused,
        ):
            socket.receive_json()
        assert refused.value.code == WEBSOCKET_FORBIDDEN, origin


def test_websocket_from_the_page_itself_is_accepted(workspace):
    """Every real browser sends an Origin header; the page's own origin must pass."""
    client, _ = workspace

    with client.websocket_connect(SOCKET, headers={"origin": "http://localhost:8765"}) as socket:
        assert socket.receive_json()["type"] == "init"


# ---- operations ----


def test_a_new_tab_receives_the_current_state(workspace):
    client, _ = workspace

    with client.websocket_connect(SOCKET) as socket:
        init = socket.receive_json()

    assert init["type"] == "init"
    assert [cell["id"] for cell in init["cells"]] == ["c01", "c02"]
    assert init["title"] == "day1_workspace.py"
    assert init["instance"]["name"] == "" and init["instance"]["checkout"], "which Workspace this is"


def test_a_workspace_says_which_instance_it_is_at_its_own_address_only(workspace):
    client, session = workspace

    identity = client.get("/.aisb-workspace/instance").json()
    assert identity["checkout"] == str(session.files.root) and identity["name"] == ""
    assert identity["lab"] == "day1_workspace.py" and isinstance(identity["pid"], int)
    assert {"version", "started_at", "tabs"} <= identity.keys()

    relayed = client.get("http://8765.localhost:8765/.aisb-workspace/instance")
    assert relayed.status_code == 404 and "checkout" not in relayed.text, "never on a relayed address"


def test_a_lab_open_in_another_instance_is_not_opened_here(tmp_path):
    for name in ("day1_workspace.py", "day2_workspace.py"):
        (tmp_path / name).write_text(LAB)
    session = LabSession.open(
        LabFiles(tmp_path / "day1_workspace.py"), FakeKernel(), delays=Delays(save=0, lint=0, output=0)
    )
    opened = []
    workspace = Workspace(
        tmp_path,
        lambda path: opened.append(path),
        OpenLab(session, assistant=None),
        open_elsewhere=lambda lab: ("alice", 8790) if lab == "day2_answers.py" else None,
    )
    static = tmp_path / "static"
    static.mkdir()

    app = create_app(workspace, static_dir=static)
    with TestClient(app, base_url=ADDRESS) as client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        refused = request(socket, "open_lab", path="day2_workspace.py")

    assert refused["error"]["code"] == "lab_open_elsewhere"
    assert "alice" in refused["error"]["message"] and "8790" in refused["error"]["message"]
    assert opened == [], "the open lab stays open"


def test_an_edit_reaches_other_tabs_with_its_origin(workspace):
    client, _ = workspace

    with client.websocket_connect(SOCKET) as first, client.websocket_connect(SOCKET) as second:
        first_tab = first.receive_json()["tab"]
        second.receive_json()
        first.send_json({"op": "set_source", "id": "c02", "source": "print two"})

        while (event := second.receive_json())["type"] in ("presence", "ports"):
            pass  # who is connected, and the forwarded ports: not what this test is about

    assert (event["type"], event["source"], event["origin"]) == ("cell_source", "print two", first_tab)


def test_running_a_cell_streams_its_state_and_output(workspace):
    client, session = workspace

    with client.websocket_connect(SOCKET) as socket:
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

    with client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        inserted = request(socket, "insert_cell", source="x = 1", after="c02")
        completion = request(socket, "complete", code="pri", cursor=3)

    assert inserted["id"] == "c03"
    assert completion["matches"] == ["print"]


def test_a_ping_is_answered_at_once_while_operations_keep_their_order(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    static = tmp_path / "static"
    static.mkdir()
    session = LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))
    workspace = Workspace(session.files.root, lambda path: None, OpenLab(session, assistant=None))
    finished = []

    async def slow(message, tab):  # opening a lab, say, while its old kernel is still starting
        await asyncio.sleep(0.5)
        finished.append("slow")

    async def quick(message, tab):
        finished.append("quick")

    with TestClient(create_app(workspace, static_dir=static), base_url=ADDRESS) as client:
        workspace.operations |= {"slow": slow, "quick": quick}
        with client.websocket_connect(SOCKET) as socket:
            socket.receive_json()
            for req, op in enumerate(["slow", "quick", "ping"], start=1):
                socket.send_json({"op": op, "req": req})
            replies = []
            while len(replies) < 3:
                if (message := socket.receive_json())["type"] == "reply":
                    replies.append(message["req"])

    assert replies == [3, 1, 2], "the ping first; the others in the order sent"
    assert finished == ["slow", "quick"]


def test_a_slow_completion_does_not_hold_up_the_operations_sent_after_it(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    static = tmp_path / "static"
    static.mkdir()
    session = LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))
    workspace = Workspace(session.files.root, lambda path: None, OpenLab(session, assistant=None))

    async def complete(message, tab):  # waiting for a busy kernel, then for jedi
        await asyncio.sleep(0.5)
        return {"matches": []}

    async def interrupt(message, tab):
        return None

    with TestClient(create_app(workspace, static_dir=static), base_url=ADDRESS) as client:
        workspace.operations |= {"complete": complete, "interrupt": interrupt}
        with client.websocket_connect(SOCKET) as socket:
            socket.receive_json()
            socket.send_json({"op": "complete", "req": 1, "code": "pd.", "cursor": 3})
            socket.send_json({"op": "interrupt", "req": 2})
            replies = []
            while len(replies) < 2:
                if (message := socket.receive_json())["type"] == "reply":
                    replies.append(message["req"])

    assert replies == [2, 1], "Stop is not kept waiting for the completion sent before it"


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

    with client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        reply = request(socket, op, **fields)

    assert reply["error"]["code"] == code


def test_a_run_is_refused_when_the_kernel_could_not_start(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(
        LabFiles(path), FakeKernel(fail_to_start=True), delays=Delays(save=0, lint=0, output=0)
    )
    with (
        TestClient(serve(session, tmp_path), base_url=ADDRESS) as client,
        client.websocket_connect(SOCKET) as socket,
    ):
        socket.receive_json()
        while session.kernel_status != "failed":
            socket.receive_json()
        reply = request(socket, "run", ids=["c02"])

    assert reply["error"]["code"] == "kernel_unavailable"


# ---- who is connected ----


def latest_presence(socket, until):
    """The presence events a tab receives, up to the first that satisfies `until`."""
    while True:
        event = socket.receive_json()
        if event["type"] == "presence" and until(event["people"]):
            return event["people"]


def test_each_tab_is_shown_to_the_others_with_its_name_and_cell(workspace):
    client, _ = workspace

    with client.websocket_connect(SOCKET) as first, client.websocket_connect(SOCKET) as second:
        first_tab = first.receive_json()["tab"]
        people = latest_presence(first, lambda people: len(people) == 2)
        assert [person["name"] for person in people] == ["Guest 1", "Guest 2"]
        assert [person["colour"] for person in people] == [0, 1]

        first.send_json({"op": "set_name", "name": "  Sam   Smith "})
        first.send_json({"op": "set_focus", "cell": "c02"})
        people = latest_presence(second, lambda people: people[0]["cell"] == "c02")
        assert people[0] == {"tab": first_tab, "name": "Sam Smith", "colour": 0, "cell": "c02"}

    with client.websocket_connect(SOCKET) as third:
        # Those who left are gone, and the lowest guest number is free again.
        assert latest_presence(third, lambda people: True) == [
            {"tab": "tab3", "name": "Guest 1", "colour": 0, "cell": None}
        ]


def test_a_page_hears_which_interface_the_server_has(tmp_path):
    (tmp_path / "index.html").write_text('<script type="module" src="./assets/index-Ab_1.js"></script>')
    workspace = Workspace(tmp_path, lambda path: None)
    app = create_app(workspace, static_dir=tmp_path)
    with TestClient(app, base_url=ADDRESS) as client, client.websocket_connect(SOCKET) as socket:
        assert socket.receive_json()["instance"]["interface"] == "index-Ab_1.js"
