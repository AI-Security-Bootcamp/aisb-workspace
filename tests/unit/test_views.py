"""Views: the pages the assistant makes, from its tool call to the site each is served as."""

import json

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from aisb_workspace.assistant.agent import Assistant
from aisb_workspace.assistant.tools import NotebookTools
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.core.telemetry import EventLog
from aisb_workspace.core.views import ViewError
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
    views = [{"name": "roc", "title": "ROC curves", "revision": 1}]
    assert {"type": "views", "views": views} in events
    assert session.snapshot()["views"] == views


async def test_a_view_shown_again_has_a_new_revision_and_survives_a_restart(session):
    tools = NotebookTools(session)
    write_page(session, "roc")
    await tools.show_view({"name": "roc", "title": "ROC"})
    await tools.show_view({"name": "roc", "title": "ROC, second try"})

    again = LabSession.open(session.files, FakeKernel())

    assert again.snapshot()["views"] == [{"name": "roc", "title": "ROC, second try", "revision": 2}]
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
