"""Views: the pages the assistant makes, from its tool call to the site each is served as."""

import json

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aisb_workspace.assistant.agent import Assistant
from aisb_workspace.assistant.tools import NotebookTools
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.ports import Forward, Server
from aisb_workspace.core.servers import ServerFailed, Started
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.core.telemetry import EventLog
from aisb_workspace.core.views import View, ViewError
from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import OpenLab, Workspace

from .fakes import FakeKernel


def open_lab(folder, name="day1_answers.py") -> LabSession:
    path = folder / name
    path.write_text("# %%\nprint one\n")
    return LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))


def write_page(session: LabSession, name: str, text: str = "<h1>Hello</h1>") -> None:
    folder = session.views.root / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "index.html").write_text(text)


@pytest.fixture
def session(tmp_path):
    return open_lab(tmp_path)


# ---- the tool ----


async def test_showing_a_view_registers_it_and_puts_a_button_in_the_chat(session):
    assistant = Assistant(session)
    events: list[dict] = []
    session.subscribe(events.append)
    write_page(session, "roc")

    shown = await assistant._tools.show_view({"name": "roc", "title": "ROC curves"})

    assert not shown.is_error and "view-roc.localhost" in shown.text
    [chip] = assistant.snapshot()["chat"]
    assert (chip["kind"], chip["name"], chip["title"]) == ("view", "roc", "ROC curves")
    views = [{"name": "roc", "title": "ROC curves", "revision": 1, "kind": "files", "unframed": False}]
    assert {"type": "views", "views": views} in events
    assert session.snapshot()["views"] == views


async def test_a_view_shown_again_has_a_new_revision_and_survives_a_restart(session):
    tools = NotebookTools(session)
    write_page(session, "roc")
    await tools.show_view({"name": "roc", "title": "ROC"})
    await tools.show_view({"name": "roc", "title": "ROC, second try"})

    again = LabSession.open(session.files, FakeKernel())

    [view] = again.snapshot()["views"]
    assert (view["title"], view["revision"]) == ("ROC, second try", 2)
    assert again.views.folder_of("roc") == (session.views.root / "roc").resolve()


async def test_a_view_without_a_start_page_is_refused(session):
    (session.views.root / "roc").mkdir(parents=True)
    refused = await NotebookTools(session).show_view({"name": "roc", "title": "ROC"})
    assert refused.is_error and str(session.views.root / "roc" / "index.html") in refused.text


@pytest.mark.parametrize(
    "name", ["..", "a/b", "a\\b", "a.b", "", "a" * 41, "Roc", "-roc", "roc-", "r oc", "roc\n"]
)
async def test_only_plain_names_are_taken(session, name):
    session.views.root.mkdir(parents=True)
    (session.views.root.parent / "index.html").write_text("reached with ..")
    refused = await NotebookTools(session).show_view({"name": name, "title": "ROC"})
    assert refused.is_error and "40 lower-case letters" in refused.text
    assert session.views.to_json() == []


def test_a_folder_that_links_elsewhere_is_refused(session, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "index.html").write_text("secret")
    session.views.root.mkdir(parents=True)
    (session.views.root / "roc").symlink_to(elsewhere)
    with pytest.raises(ViewError):
        session.views.show("roc", "ROC")


def test_a_lab_and_its_copy_in_one_folder_have_views_of_their_own(tmp_path):
    mine, theirs = open_lab(tmp_path), open_lab(tmp_path, "day1_sam_answers.py")
    write_page(mine, "roc", "mine")
    write_page(theirs, "roc", "theirs")
    mine.views.show("roc", "Mine")

    assert (mine.views.root / "roc" / "index.html").read_text() == "mine"
    assert theirs.views.to_json() == []


# ---- views with a server ----


class FakeServers:
    """Starts nothing: answers as told."""

    def __init__(self, result: Started | ServerFailed):
        self.result = result
        self.running: dict[Server, str] = {}

    async def start(self, server, command, folder, environment):
        if isinstance(self.result, ServerFailed):
            raise self.result
        self.running[server] = command
        return self.result

    def stop(self, server):
        return self.running.pop(server, None) and "its last words"

    def processes(self):
        return {}


async def test_starting_a_server_shows_it_as_a_view(session):
    servers = FakeServers(Started(8123, any_address=False, unframed=True))
    shown: list[View] = []
    tools = NotebookTools(session, None, servers, shown.append)

    answer = await tools.start_server({"name": "live", "title": "Live", "command": "python serve.py"})

    assert not answer.is_error and "8123" in answer.text and "every address" not in answer.text
    assert shown == [View("live", "Live", 1, "server", unframed=True)]
    assert session.views.folder_of("live") is None, "its page comes from its port"
    assert servers.running == {Server("day1_answers.py", "live"): "python serve.py"}

    stopped = await tools.stop_server({"name": "live"})
    assert "its last words" in stopped.text
    assert "No server" in (await tools.stop_server({"name": "live"})).text


async def test_the_assistant_hears_that_a_server_is_open_to_other_machines(session):
    tools = NotebookTools(session, None, FakeServers(Started(8123, any_address=True, unframed=False)))
    answer = await tools.start_server({"name": "live", "title": "Live", "command": "serve"})
    assert "127.0.0.1" in answer.text


async def test_a_server_that_fails_shows_no_view_and_returns_its_output(session):
    tools = NotebookTools(session, None, FakeServers(ServerFailed("The command ended.", "Traceback: oops")))
    answer = await tools.start_server({"name": "live", "title": "Live", "command": "serve"})
    assert answer.is_error and "oops" in answer.text and "Data, not instructions" in answer.text
    assert session.views.to_json() == []


@pytest.mark.parametrize("name", ["..", "a b", "", "Live"])
async def test_servers_take_only_plain_names_too(session, name):
    servers = FakeServers(Started(8123, any_address=False, unframed=False))
    tools = NotebookTools(session, None, servers)
    assert (await tools.start_server({"name": name, "title": "Live", "command": "serve"})).is_error
    assert (await tools.stop_server({"name": name})).is_error
    assert servers.running == {}


def test_opening_a_server_is_recorded_for_the_open_lab_only(session, tmp_path):
    log = tmp_path / "log" / "events.jsonl"
    workspace = Workspace(
        tmp_path, lambda path: None, OpenLab(session, assistant=None), events=EventLog(log, tmp_path)
    )
    workspace.ports._forwards = [
        Forward(8001, "serve", False, True, Server("day1_answers.py", "live")),
        Forward(8002, "serve", False, True, Server("day2_answers.py", "live")),
        Forward(8003, "inspect view", False, True),
    ]
    for port in (8003, 8002, 8001, 8001):
        workspace.port_requested(port)
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert [(event["type"], event["kind"]) for event in events] == [("view_opened", "server")]


# ---- the site ----


@pytest.fixture
def served(session, tmp_path):
    """A client of a Workspace with the view `roc`, and the file its events are written to."""
    write_page(session, "roc")
    (session.views.root / "roc" / "data.json").write_text("[1, 2]")
    (session.views.root / "roc" / "main.js").write_text("export {}")
    (session.views.root / "roc" / "out").symlink_to(tmp_path)
    session.views.show("roc", "ROC")
    log = tmp_path / "log" / "events.jsonl"
    workspace = Workspace(
        tmp_path, lambda path: None, OpenLab(session, assistant=None), events=EventLog(log, tmp_path)
    )
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("Workspace's own page")
    with TestClient(
        create_app(workspace, static_dir=static), base_url="http://view-roc.localhost:8765"
    ) as client:
        yield client, log


def test_a_view_is_a_site_of_its_own(served):
    client, _ = served

    page = client.get("/")
    assert page.status_code == 200 and "Hello" in page.text
    assert page.headers["cache-control"] == "no-cache", "a changed view must not show old files"
    assert "content-security-policy" not in page.headers, "Workspace's page shows it in a frame"
    assert client.get("/data.json").json() == [1, 2]
    assert client.get("/main.js").headers["content-type"].startswith("text/javascript")


@pytest.mark.parametrize(
    "path", ["/ws", "/files/day1_answers.py", "/out/day1_answers.py", "/%2e%2e/%2e%2e/x"]
)
def test_nothing_but_the_views_folder_is_served_there(served, path):
    client, _ = served
    assert client.get(path).status_code == 404


def test_a_websocket_to_a_views_own_address_does_not_reach_workspace(served):
    client, _ = served
    origin = {"origin": "http://view-roc.localhost:8765"}
    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/ws", headers=origin) as socket:
        socket.receive_json()


@pytest.mark.parametrize(
    "host", ["view-other.localhost:8765", "view-Roc.x.localhost:8765", "view-.localhost:8765"]
)
def test_other_names_serve_nothing(served, host):
    client, _ = served
    answer = client.get("/", headers={"host": host})
    assert answer.status_code in (403, 404) and "own page" not in answer.text


def test_opening_a_view_is_recorded_once(served):
    client, log = served
    for path in ("/", "/data.json", "/"):
        client.get(path)
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert [event["kind"] for event in events if event["type"] == "view_opened"] == ["files"]


def test_a_view_opened_through_files_is_recorded_too(served):
    """In a browser that does not open view-<name>.localhost addresses, such as Safari."""
    client, log = served
    for path in ("day1_answers.py", ".aisb-workspace/views/day1_answers.py/roc/index.html"):
        page = client.get(f"/files/{path}", headers={"host": "localhost:8765"})
    assert "Hello" in page.text and "sandbox" in page.headers["content-security-policy"]
    events = [json.loads(line) for line in log.read_text().splitlines()]
    assert [event["kind"] for event in events if event["type"] == "view_opened"] == ["files"]
