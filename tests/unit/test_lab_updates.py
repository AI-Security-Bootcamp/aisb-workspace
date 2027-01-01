"""The handed-out lab is updated while someone works in their copy of it."""

import asyncio
import os
import subprocess
import time

import pytest

from aisb_workspace.assistant.agent import Assistant
from aisb_workspace.assistant.merge_update import merge_instructions
from aisb_workspace.core.answers import prepare_work_file, version_of
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession
from aisb_workspace.core.telemetry import EventLog, LabTelemetry
from aisb_workspace.labfile import parse_lab

from .fakes import FakeKernel

LAB = """\
# ---
# aisb:
#   title: "Monitoring"
#   files:
#     - utils.py
# ---

# %% [markdown]
# Double it.

# %% exercise="double"
def double(x):
    pass
"""
UPDATED = LAB.replace("Double it.", "Double it, please.")


def git(folder, *arguments):
    subprocess.run(
        ["git", "-C", folder, "-c", "user.name=a", "-c", "user.email=a@b.c", *arguments], check=True
    )


@pytest.fixture
def lab(tmp_path):
    """A committed lab."""
    git(tmp_path, "init", "-q")
    path = tmp_path / "section2_workspace.py"
    path.write_text(LAB)
    (tmp_path / "utils.py").write_text("")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "lab")
    return path


async def started(lab):
    async def no_findings(cells):
        return {}

    files = LabFiles(prepare_work_file(lab))
    session = LabSession.open(
        files, FakeKernel(), delays=Delays(save=0, lint=0, output=0), linter=no_findings
    )
    events = []
    session.subscribe(lambda event: events.append(event) if event["type"] == "lab_update" else None)
    await session.start()
    return session, events


async def test_an_update_is_offered_and_changes_nothing_by_itself(lab):
    session, events = await started(lab)
    assert session.snapshot()["lab_update"] is None

    answers = session.files.lab_path.read_text()
    lab.write_text(UPDATED)
    session.check_lab_update()

    offer = {"version": version_of(lab), "restart": False}
    assert events == [{"type": "lab_update", "lab_update": offer}]
    assert session.snapshot()["lab_update"] == offer
    assert session.files.lab_path.read_text() == answers
    assert session.lab_update_changes() == (LAB, UPDATED)


async def test_an_update_made_while_workspace_was_stopped_is_offered_at_the_start(lab):
    first, _ = await started(lab)
    await first.close()
    lab.write_text(UPDATED)
    session, _ = await started(lab)
    assert session.lab_update is not None


async def test_not_now_hides_an_update_until_the_next_one(lab):
    session, events = await started(lab)
    lab.write_text(UPDATED)
    session.check_lab_update()
    session.dismiss_lab_update()
    assert events[-1]["lab_update"] is None
    await session.close()

    session, _ = await started(lab)
    assert session.lab_update is None, "also after a restart"
    lab.write_text(UPDATED.replace("please", "twice"))
    session.check_lab_update()
    assert session.lab_update is not None


async def test_merged_by_hand_the_header_names_the_new_version(lab):
    session, events = await started(lab)
    session.set_source("c02", "def double(x):\n    return 2 * x", "participant")
    lab.write_text(UPDATED)
    session.check_lab_update()

    session.finish_lab_update()
    await session.settle()

    assert events[-1]["lab_update"] is None
    saved = session.files.lab_path.read_text()
    assert parse_lab(saved).settings.copied_version == version_of(lab)
    assert "return 2 * x" in saved


async def test_a_merge_in_the_file_ends_the_offer(lab):
    """As the assistant does it: new instructions, and the new version in the header."""
    session, events = await started(lab)
    session.set_source("c02", "def double(x):\n    return 2 * x", "participant")
    await session.settle()
    lab.write_text(UPDATED)
    session.check_lab_update()

    answers = session.files.lab_path
    before = parse_lab(answers.read_text()).settings.copied_version
    answers.write_text(
        answers.read_text().replace("Double it.", "Double it, please.").replace(before, version_of(lab))
    )
    session.check_lab_file()

    assert events[-1]["lab_update"] is None
    instructions, exercise = session.notebook.cells
    assert instructions.source == "Double it, please." and instructions.review_by == "outside"
    assert instructions.locked
    assert "return 2 * x" in exercise.source and exercise.review_baseline is None


async def test_a_change_to_the_header_comments_only_is_not_offered(lab):
    session, events = await started(lab)
    lab.write_text(LAB.replace("# aisb:", "# # Generated from section2_solution.py.\n# aisb:"))
    session.check_lab_update()
    assert events == []


async def test_changed_settings_alone_are_offered_and_taken_over(lab):
    """Another solutions file, say: the copy would keep looking in the old one."""
    session, events = await started(lab)
    session.set_source("c02", "def double(x):\n    return 2 * x", "participant")
    new_settings = "# aisb:\n#   solutions: section2_new_solution.py\n#   python: .venv-new"
    lab.write_text(LAB.replace("# aisb:", new_settings).replace("utils.py", "helpers.py"))
    session.check_lab_update()
    assert events[-1]["lab_update"] is not None

    session.finish_lab_update()
    await session.settle()

    saved = session.files.lab_path.read_text()
    settings = parse_lab(saved).settings
    assert (settings.solutions, settings.python) == ("section2_new_solution.py", ".venv-new")
    assert settings.files == ["helpers.py"] and settings.copied_from == lab.name
    assert settings.copied_version == version_of(lab) and session.lab_update is None
    assert "return 2 * x" in saved


async def test_a_personal_copy_keeps_its_own_title_when_settings_change(lab):
    session, _ = await started(lab)
    copy = lab.with_name("section2_sam_answers.py")
    session.copy_to(copy, "Monitoring (2)")
    sams = LabSession.open(LabFiles(copy), FakeKernel(), delays=Delays(save=0, lint=0, output=0))
    lab.write_text(LAB.replace('"Monitoring"', '"Monitoring agents"\n#   python: .venv-new'))
    sams.check_lab_update()
    sams.finish_lab_update()
    assert (sams.notebook.settings.title, sams.notebook.settings.python) == ("Monitoring (2)", ".venv-new")

    session.check_lab_update()
    session.finish_lab_update()
    assert session.notebook.settings.title == "Monitoring agents"


async def test_changed_helper_files_need_a_restart_of_python(lab):
    session, events = await started(lab)
    lab.write_text(UPDATED)
    helper = lab.with_name("utils.py")
    os.utime(helper, (time.time() + 5, time.time() + 5))
    session.check_lab_update()
    assert events[-1]["lab_update"]["restart"]

    os.utime(helper, (time.time() - 5, time.time() - 5))  # older than the Python started next
    await session.restart_kernel()
    assert not events[-1]["lab_update"]["restart"]


async def test_a_version_git_does_not_have_is_still_noticed(lab):
    lab.write_text(LAB + "\n# %%\nnot_committed = 1\n")
    session, _ = await started(lab)
    lab.write_text(UPDATED)
    session.check_lab_update()
    assert session.lab_update is not None
    assert session.lab_update_changes() == (None, UPDATED)
    assert "git does not have the version" in (merge_instructions(session) or "")


async def test_the_assistant_is_told_which_versions_to_merge(lab, monkeypatch):
    session, _ = await started(lab)
    assistant = Assistant(session)

    async def never_answers():
        await asyncio.Event().wait()

    monkeypatch.setattr(assistant, "_converse", never_answers)
    await assistant.merge_lab_update()
    assert assistant.snapshot()["chat"] == [], "there is nothing to merge"

    old = version_of(lab)
    lab.write_text(UPDATED)
    session.check_lab_update()
    await assistant.merge_lab_update()

    # The participant sees a plain request; the assistant gets the details with it.
    assert [item["text"] for item in assistant.snapshot()["chat"]] == [
        "This lab was updated. Merge the update into my answers."
    ]
    prompt = assistant._prompts.get_nowait()
    assert prompt is not None
    for expected in (f"git cat-file blob {old}", f'copied_version: "{version_of(lab)}"', str(lab)):
        assert expected in prompt
    assistant._worker.cancel()


async def test_offers_and_merges_are_recorded_for_the_instructors(lab, tmp_path):
    written = []

    class Log(EventLog):
        def __init__(self):
            pass

        def write(self, type, **fields):
            written.append((type, fields["lab"], fields["file"]))

    session, _ = await started(lab)
    session.subscribe(LabTelemetry(Log(), session, "section2_workspace.py", "section2_answers.py"))
    lab.write_text(UPDATED)
    session.check_lab_update()
    session.dismiss_lab_update()
    lab.write_text(UPDATED + "\n# %%\nx = 1\n")
    session.check_lab_update()
    session.finish_lab_update()

    names = ("section2_workspace.py", "section2_answers.py")
    assert [event for event in written if event[0].startswith("lab_update")] == [
        ("lab_update_offered", *names),
        ("lab_update_dismissed", *names),
        ("lab_update_offered", *names),
        ("lab_update_merged", *names),
    ]
