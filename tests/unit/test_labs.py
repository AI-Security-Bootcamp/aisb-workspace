"""Opening other labs from the page, and starting without one."""

import os

import pytest
from starlette.testclient import TestClient

from aisb_workspace.core.answers import prepare_work_file
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.labfile import parse_lab
from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import OpenLab, Workspace

from .fakes import FakeKernel

ADDRESS = "http://localhost:8765"
SOCKET = "ws://localhost:8765/ws"


def lab(title: str) -> str:
    return f"# ---\n# aisb:\n#   title: {title}\n# ---\n\n# %%\nprint('{title}')\n"


@pytest.fixture
def repository(tmp_path):
    """A repository with two labs, plus files that are not labs or not inside it."""
    root = tmp_path / "aisb"
    (root / ".git").mkdir(parents=True)
    for path, title in [
        ("1.1-intro/day1_workspace.py", "Intro"),
        ("2.2-monitoring/day2_workspace.py", "Monitoring"),
    ]:
        (root / path).parent.mkdir(exist_ok=True)
        (root / path).write_text(lab(title))
    (root / "2.2-monitoring/day2_utils.py").write_text("x = 1\n")
    (root / ".venv/lib").mkdir(parents=True)
    (root / ".venv/lib/vendored_workspace.py").write_text(lab("Hidden"))
    (root / "broken_workspace.py").write_text("# ---\n# aisb:\n#   bogus: 1\n# ---\n")
    (tmp_path / "outside_workspace.py").write_text(lab("Outside"))
    os.symlink(tmp_path / "outside_workspace.py", root / "link_workspace.py")
    return root


@pytest.fixture
def opened(repository):
    """Every lab the workspace opened, with its fake kernel, in order."""
    return []


def start(repository, opened, first: str | None):
    def open_lab(path):
        kernel = FakeKernel()
        session = LabSession.open(LabFiles(path), kernel, delays=Delays(save=0, lint=0, output=0))
        opened.append((session, kernel))
        return OpenLab(session, assistant=None)

    initial = open_lab(prepare_work_file(repository / first)) if first else None
    workspace = Workspace(repository, open_lab, initial)
    return TestClient(create_app(workspace, static_dir=repository), base_url=ADDRESS), workspace


def request(socket, op, **fields):
    """Send an operation and return its reply, skipping the events in between."""
    socket.send_json({"op": op, "req": 1, **fields})
    while (message := socket.receive_json())["type"] != "reply":
        pass
    return message


def next_event(socket, kind):
    while (message := socket.receive_json())["type"] != kind:
        pass
    return message


def entry(stem, title):
    """A handed-out lab as `list_labs` gives it."""
    return {"path": f"{stem}_workspace.py", "title": title, "opens": f"{stem}_answers.py", "copy": False}


def test_the_labs_in_the_repository_are_listed(repository, opened):
    client, _ = start(repository, opened, "1.1-intro/day1_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        reply = request(socket, "list_labs")

    # Hidden folders such as .venv are skipped, and so is a symlink that leads out of the repository.
    # A lab is listed once, whether or not it was opened before.
    assert reply["labs"] == [
        entry("1.1-intro/day1", "Intro"),
        entry("2.2-monitoring/day2", "Monitoring"),
        entry("broken", None),
    ]


def test_opening_a_lab_moves_every_tab_to_it_and_closes_the_old_one(repository, opened):
    client, _ = start(repository, opened, "1.1-intro/day1_workspace.py")
    with client, client.websocket_connect(SOCKET) as first, client.websocket_connect(SOCKET) as second:
        assert first.receive_json()["title"] == "Intro"
        assert second.receive_json()["title"] == "Intro"

        assert "error" not in request(first, "open_lab", path="2.2-monitoring/day2_workspace.py")
        init = next_event(second, "init")
        assert (init["title"], init["path"]) == ("Monitoring", "2.2-monitoring/day2_answers.py")

        # Operations now act on the new lab.
        request(second, "set_source", id="c01", source="print('changed')")
        old_session, new_session = opened[0][0], opened[1][0]
        assert new_session.notebook.cells[0].source == "print('changed')"
        assert old_session.notebook.cells[0].source == "print('Intro')"

    assert opened[1][1].started == 1


def test_opening_the_open_lab_again_changes_nothing(repository, opened):
    client, _ = start(repository, opened, "1.1-intro/day1_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        assert "error" not in request(socket, "open_lab", path="1.1-intro/day1_workspace.py")

    assert len(opened) == 1


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("../outside_workspace.py", "lab_not_found"),
        ("link_workspace.py", "lab_not_found"),  # leads outside the repository
        ("2.2-monitoring/day2_utils.py", "lab_not_found"),  # not a lab
        ("missing_workspace.py", "lab_not_found"),
        ("broken_workspace.py", "invalid_lab"),
    ],
)
def test_only_valid_labs_inside_the_repository_open(repository, opened, path, code):
    client, _ = start(repository, opened, "1.1-intro/day1_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        reply = request(socket, "open_lab", path=path)
        # The open lab stays open.
        assert request(socket, "set_source", id="c01", source="x = 1") == {"type": "reply", "req": 1}

    assert reply["error"]["code"] == code
    assert len(opened) == 1


def test_without_a_lab_the_page_can_list_and_open_one(repository, opened):
    client, _ = start(repository, opened, None)
    with client, client.websocket_connect(SOCKET) as socket:
        first = socket.receive_json()
        assert (first["type"], first["tab"], first["instance"]["name"]) == ("no_lab", "tab1", "")
        assert client.get("/files/2.2-monitoring/day2_utils.py").status_code == 404
        assert request(socket, "run_all")["error"]["code"] == "unknown_operation"
        assert len(request(socket, "list_labs")["labs"]) == 3

        # The new lab arrives before the reply.
        socket.send_json({"op": "open_lab", "path": "2.2-monitoring/day2_workspace.py"})
        assert next_event(socket, "init")["title"] == "Monitoring"
        # Files next to the lab are served once it is open.
        assert client.get("/files/day2_utils.py").text == "x = 1\n"


# ---- copies ----


def test_a_copy_holds_the_lab_as_on_screen_under_its_own_name(repository, opened):
    client, _ = start(repository, opened, "2.2-monitoring/day2_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        request(socket, "set_source", id="c01", source="print('typed, not saved yet')")
        reply = request(socket, "copy_lab", owner="Sam Smith")
        labs = request(socket, "list_labs")["labs"]

    assert reply == {
        "type": "reply",
        "req": 1,
        "path": "2.2-monitoring/day2_sam_smith_answers.py",
        # A Workspace of its own, named after the owner: its own port, terminal and Python.
        "command": "aisb-workspace --name sam_smith 2.2-monitoring/day2_sam_smith_answers.py",
    }
    copy = repository / "2.2-monitoring/day2_sam_smith_answers.py"
    assert "typed, not saved yet" in copy.read_text()
    # Listed below its lab.
    assert labs[1:3] == [
        entry("2.2-monitoring/day2", "Monitoring"),
        {
            "path": "2.2-monitoring/day2_sam_smith_answers.py",
            # Numbered, so the menu and the top bar tell it from the original.
            "title": "Monitoring (2)",
            "opens": "2.2-monitoring/day2_sam_smith_answers.py",
            "copy": True,
        },
    ]
    assert parse_lab(copy.read_text()).settings.copied_from == "day2_workspace.py"


def test_copies_are_numbered_like_a_file_managers(repository, opened):
    client, _ = start(repository, opened, "2.2-monitoring/day2_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        request(socket, "copy_lab", owner="Sam")
        request(socket, "copy_lab", owner="Alex")
        request(socket, "open_lab", path="2.2-monitoring/day2_sam_answers.py")
        socket.receive_json()
        # A copy of a copy is another copy of the original, not "Monitoring (2) (2)".
        request(socket, "copy_lab", owner="Kim")
        titles = {lab["path"]: lab["title"] for lab in request(socket, "list_labs")["labs"]}

    assert titles["2.2-monitoring/day2_sam_answers.py"] == "Monitoring (2)"
    assert titles["2.2-monitoring/day2_alex_answers.py"] == "Monitoring (3)"
    assert titles["2.2-monitoring/day2_kim_answers.py"] == "Monitoring (4)"


@pytest.mark.parametrize(("owner", "code"), [("sam", "lab_exists"), (" ?! ", "bad_request")])
def test_a_copy_is_refused_over_an_existing_file_or_without_a_name(repository, opened, owner, code):
    (repository / "2.2-monitoring/day2_sam_answers.py").write_text("# %%\nkept = True\n")
    client, _ = start(repository, opened, "2.2-monitoring/day2_workspace.py")
    with client, client.websocket_connect(SOCKET) as socket:
        socket.receive_json()
        reply = request(socket, "copy_lab", owner=owner)

    assert reply["error"]["code"] == code
    assert (repository / "2.2-monitoring/day2_sam_answers.py").read_text() == "# %%\nkept = True\n"


def test_an_edit_meant_for_the_lab_before_does_not_land_in_the_one_just_opened(repository, opened):
    """A partner's tab opens lab B while this tab's edit of lab A's c01 is on its way."""
    client, _ = start(repository, opened, "1.1-intro/day1_workspace.py")
    monitoring = repository / "2.2-monitoring/day2_answers.py"
    with client, client.websocket_connect(SOCKET) as partner, client.websocket_connect(SOCKET) as this_tab:
        request(partner, "open_lab", path="2.2-monitoring/day2_workspace.py")

        reply = request(
            this_tab, "set_source", id="c01", source="answer_a = 42", lab="1.1-intro/day1_answers.py"
        )
        assert reply["error"]["code"] == "lab_changed"
        run = request(this_tab, "run", ids=["c01"], lab="1.1-intro/day1_answers.py")
        assert run["error"]["code"] == "lab_changed"

        # Once the tab knows which lab is open, its operations go through.
        ok = request(
            this_tab, "set_source", id="c01", source="print('B')", lab="2.2-monitoring/day2_answers.py"
        )
        assert "error" not in ok

    session, _ = opened[-1]
    assert "answer_a" not in session.notebook.get("c01").source
    assert "answer_a" not in monitoring.read_text() and "print('B')" in monitoring.read_text()


def test_a_copy_for_a_long_name_gets_a_command_that_runs(tmp_path):
    from aisb_workspace.core.instance import MAX_NAME, check_name, name_for

    long_owner = "Maria-Theresa Walburga Amalia Christina von Habsburg"
    name = name_for(long_owner)

    assert check_name(name) == name and len(name) <= MAX_NAME and not name.endswith("_")
    assert name_for("Sam Smith") == "sam_smith", "an ordinary name is unchanged"
    assert name_for(" -- ") == "", "no letters or digits: refused, as before"
