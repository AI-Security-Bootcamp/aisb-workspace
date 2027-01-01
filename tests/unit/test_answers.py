"""Working in a copy of the handed-out lab, which itself never changes."""

import subprocess

import pytest
from starlette.testclient import TestClient

from aisb_workspace.core.answers import NotWorkspaceAnswers, prepare_work_file, version_of
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.labfile import LabFileError, parse_lab
from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import OpenLab, Workspace

from .fakes import FakeKernel

LAB = """\
# ---
# # Handed-out lab for AISB Workspace.
# # Generated from section2_solution.py.
# aisb:
#   title: "Monitoring"
#   python: .venv-day2
# ---

# %% [markdown]
# Double it.

# %% exercise="double"
def double(x):
    pass
"""


@pytest.fixture
def repository(tmp_path):
    subprocess.run(["git", "init", "-q", tmp_path], check=True)
    (tmp_path / "2.2").mkdir()
    (tmp_path / "2.2/section2_workspace.py").write_text(LAB)
    return tmp_path


@pytest.fixture
def lab(repository):
    return repository / "2.2/section2_workspace.py"


def session_of(path):
    return LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))


def test_opening_a_lab_makes_the_answers_file(lab):
    answers = prepare_work_file(lab)

    assert answers.name == "section2_answers.py"
    settings = parse_lab(answers.read_text()).settings
    assert (settings.title, settings.python) == ("Monitoring", ".venv-day2")
    assert (settings.copied_from, settings.copied_version) == (lab.name, version_of(lab))
    # The cells are the lab's; what the handed-out file says about itself is not repeated.
    assert answers.read_text().split("\n# ---\n")[1] == LAB.split("\n# ---\n")[1]
    assert "Handed-out" not in answers.read_text() and "Generated" not in answers.read_text()


def test_the_version_is_gits_id_for_the_content(repository, lab):
    for command in (["add", "."], ["-c", "user.name=a", "-c", "user.email=a@b.c", "commit", "-qm", "lab"]):
        subprocess.run(["git", "-C", repository, *command], check=True)
    listed = subprocess.check_output(["git", "-C", repository, "ls-tree", "HEAD:2.2"], text=True)
    assert version_of(lab) and version_of(lab) in listed


async def test_work_goes_into_the_answers_file_and_is_there_when_the_lab_is_opened_again(lab):
    session = session_of(prepare_work_file(lab))
    session.set_source("c02", "def double(x):\n    return 2 * x", "participant")
    await session.close()

    again = session_of(prepare_work_file(lab))
    assert "return 2 * x" in again.notebook.get("c02").source
    assert lab.read_text() == LAB


async def test_reset_to_original_gives_the_handed_out_lab_as_it_is_now(lab):
    session = session_of(prepare_work_file(lab))
    session.set_source("c02", "def double(x):\n    return 3 * x", "participant")
    lab.write_text(LAB.replace("    pass", "    # TODO: use 2 * x\n    pass"))

    assert session.snapshot()["cells"][1]["has_original"]
    session.reset_cell("c02")

    assert session.notebook.get("c02").source == "def double(x):\n    # TODO: use 2 * x\n    pass"
    await session.close()


async def test_running_an_exercise_as_it_was_handed_out_is_no_progress(lab):
    """Starter code may run without an error, such as a form that saves an unchanged prompt."""
    session = session_of(prepare_work_file(lab))
    await session.start()
    cell = session.notebook.get("c02")

    await session.run_cells(["c02"], "participant")
    assert cell.run_ok and cell.worked_source is None

    session.set_source("c02", "def double(x):\n    return 2 * x", "participant")
    await session.run_cells(["c02"], "participant")
    assert cell.worked_source == cell.source
    await session.close()


async def test_without_the_handed_out_lab_there_is_nothing_to_reset_to(lab):
    """On another git branch, say."""
    session = session_of(prepare_work_file(lab))
    lab.unlink()

    assert not session.snapshot()["cells"][1]["has_original"]
    session.reset_cell("c02")
    assert session.notebook.get("c02").source == "def double(x):\n    pass"


def test_a_file_workspace_did_not_make_is_left_alone(lab):
    """Day 0 has the same name for the answers file with and without Workspace."""
    answers = lab.with_name("section2_answers.py")
    answers.write_text("# %%\nmine = True\n")

    with pytest.raises(NotWorkspaceAnswers, match="section2_answers.py exists already"):
        prepare_work_file(lab)
    with pytest.raises(NotWorkspaceAnswers):
        prepare_work_file(answers)
    assert answers.read_text() == "# %%\nmine = True\n"


def test_answers_that_became_invalid_are_still_workspaces(lab):
    answers = prepare_work_file(lab)
    answers.write_text(answers.read_text().replace("title:", "titel:"))
    assert prepare_work_file(lab) == answers


def test_a_lab_that_is_not_valid_leaves_no_answers_file(lab):
    lab.write_text("# ---\n# aisb:\n#   bogus: 1\n# ---\n")
    with pytest.raises(LabFileError):
        prepare_work_file(lab)
    assert not lab.with_name("section2_answers.py").exists()


def test_authors_open_the_handed_out_lab_itself(lab):
    assert prepare_work_file(lab, authoring=True) == lab
    assert not lab.with_name("section2_answers.py").exists()


# ---- from the page ----


@pytest.fixture
def page(repository):
    """Connects a tab to a Workspace without a lab, and returns a function that sends operations."""

    def open_lab(path):
        return OpenLab(session_of(path), assistant=None)

    client = TestClient(create_app(Workspace(repository, open_lab)), base_url="http://localhost:8765")
    with client, client.websocket_connect("ws://localhost:8765/ws") as socket:

        def request(op, **fields):
            socket.send_json({"op": op, "req": 1, **fields})
            while (message := socket.receive_json())["type"] != "reply":
                pass
            return message

        yield request


def test_the_page_says_why_a_lab_does_not_open(page, lab):
    lab.with_name("section2_answers.py").write_text("x = 1\n")
    error = page("open_lab", path="2.2/section2_workspace.py")["error"]
    assert error["code"] == "not_workspace_answers" and "rename that file" in error["message"]


def test_answers_for_a_lab_that_is_gone_are_still_listed(page, lab):
    prepare_work_file(lab)
    lab.unlink()
    (lab.parent / "day2_answers.py").write_text("# %%\nx = 1\n")  # not Workspace's: not listed
    assert page("list_labs")["labs"] == [
        {
            "path": "2.2/section2_answers.py",
            "title": "Monitoring",
            "opens": "2.2/section2_answers.py",
            "copy": False,
        }
    ]


@pytest.mark.parametrize("copied_from", ["sub/section2_workspace.py", "/tmp/x_workspace.py", "..", ""])
def test_answers_that_name_a_path_as_their_lab_do_not_break_the_others(page, lab, copied_from):
    """The header is content of a file, which may come from anywhere."""
    bad = lab.with_name("section9_answers.py")
    bad.write_text(f'# ---\n# aisb:\n#   copied_from: "{copied_from}"\n# ---\n\n# %%\nx = 1\n')

    assert [entry["path"] for entry in page("list_labs")["labs"]] == ["2.2/section2_workspace.py"]
    assert page("open_lab", path="2.2/section9_answers.py")["error"]["code"] == "invalid_lab"
    assert "error" not in page("open_lab", path="2.2/section2_workspace.py")
