"""The event log for the instructors (core/telemetry.py)."""

import getpass
import json
import socket

import pytest
from starlette.testclient import TestClient

from aisb_workspace.core.document import Notebook
from aisb_workspace.core.telemetry import (
    EventLog,
    LabTelemetry,
    NoLog,
    error_of,
    exercise_of,
    reported_tests,
)
from aisb_workspace.labfile import parse_lab
from aisb_workspace.server.app import create_app
from aisb_workspace.server.workspace import OpenLab, Workspace

from .test_session import Lab

LAB = """\
# %% [markdown]
# # Day 2 — Section 2

# %%
print setup

# %% [markdown]
# ### Exercise 2.2.1: Write a monitor
#
# <details><summary>Hint 1</summary>Look at the scores.</details>

# %%
print __main__.test_monitor passed.

# %% [markdown]
# ### Exercise 2.2.1a (Optional): Tune it

# %%
fail
"""


def read(log: EventLog) -> list[dict]:
    return [json.loads(line) for line in log.path.read_text().splitlines()]


def of_type(events: list[dict], kind: str) -> list[dict]:
    return [event for event in events if event["type"] == kind]


@pytest.fixture
def log(tmp_path):
    return EventLog(tmp_path / "state" / "events.jsonl", repo=tmp_path / "aisb")


# ---- the log ----


def test_every_event_says_where_and_when_it_happened(log, tmp_path):
    log.write("workspace_started", version="0.1.0")

    [event] = read(log)
    assert event["v"] == 1 and event["type"] == "workspace_started" and event["version"] == "0.1.0"
    assert event["host"] == socket.gethostname() and event["user"] == getpass.getuser()
    assert event["repo"] == str(tmp_path / "aisb") and isinstance(event["pid"], int)
    assert event["instance"] == "", "the checkout's default Workspace"
    assert event["ts"].endswith("Z")


def test_a_named_workspace_says_which_it_is(tmp_path):
    log = EventLog(tmp_path / "events.jsonl", tmp_path / "aisb", instance="alice")
    log.write("workspace_started")
    [event] = read(log)
    assert event["instance"] == "alice" and event["repo"] == str(tmp_path / "aisb")


def test_a_full_log_is_moved_aside_and_a_new_one_started(tmp_path):
    # Every event fills the log: it is moved aside before each new one, several times a second.
    log = EventLog(tmp_path / "events.jsonl", repo=tmp_path, max_bytes=1)
    for number in range(6):
        log.write("tabs", count=number)

    moved = list(tmp_path.glob("events-*.jsonl"))
    assert len(moved) == 5, "each full log is kept, none overwritten, none empty"
    counts = [
        json.loads(line)["count"] for path in [*moved, log.path] for line in path.read_text().splitlines()
    ]
    assert sorted(counts) == list(range(6)), "no event is lost"


def test_a_log_that_cannot_be_written_does_not_get_in_the_way(tmp_path):
    (tmp_path / "state").write_text("a file where the folder should be")
    EventLog(tmp_path / "state" / "events.jsonl", repo=tmp_path).write("tabs", count=1)


def test_with_recording_off_nothing_is_written(tmp_path):
    NoLog().write("tabs", count=1)
    assert list(tmp_path.iterdir()) == []


# ---- reading a lab ----


def test_a_cell_belongs_to_the_last_exercise_heading_above_it():
    notebook = Notebook.from_lab(parse_lab(LAB))
    ids = [cell.id for cell in notebook.cells]

    assert [exercise_of(notebook, cell_id) for cell_id in ids] == [
        None,
        None,
        "2.2.1",
        "2.2.1",
        "2.2.1a",
        "2.2.1a",
    ]


def test_test_results_are_read_from_what_report_prints():
    outputs = [
        {"output_type": "stream", "name": "stdout", "text": "\x1b[32m__main__.test_monitor passed.\x1b[0m\n"},
        {"output_type": "stream", "name": "stdout", "text": "__main__.test_attack failed.\n"},
        {
            "output_type": "error",
            "ename": "AssertionError",
            "evalue": "Expected 12, got 7\nmore",
            "traceback": [],
        },
    ]

    assert reported_tests(outputs) == [
        {"name": "test_monitor", "passed": True},
        {"name": "test_attack", "passed": False, "message": "Expected 12, got 7"},
    ]


@pytest.mark.parametrize(
    ("ename", "evalue", "recorded"),
    [
        ("ModuleNotFoundError", "No module named 'peft'", {"type": "ModuleNotFoundError", "module": "peft"}),
        ("AssertionError", "x" * 500, {"type": "AssertionError", "message": "x" * 299 + "…"}),
        # Other messages can hold anything, an API key included.
        ("AuthenticationError", "Incorrect API key provided: sk-abc", {"type": "AuthenticationError"}),
    ],
)
def test_an_error_is_recorded_by_type_with_only_safe_details(ename, evalue, recorded):
    assert error_of([{"output_type": "error", "ename": ename, "evalue": evalue, "traceback": []}]) == recorded


# ---- following a lab ----


async def test_runs_edits_and_kernel_trouble_are_recorded(tmp_path, log):
    lab = await Lab(tmp_path, text=LAB).start()
    telemetry = LabTelemetry(log, lab.session, "2.2-monitoring/day2_workspace.py")
    lab.session.subscribe(telemetry)
    ids = [cell.id for cell in lab.session.notebook.cells]

    await lab.session.run_cells([ids[3], ids[5]], "participant")
    lab.session.set_source(ids[3], "print edited", "participant")
    lab.session.set_source(ids[3], "print edited again", "participant")
    telemetry({"type": "kernel", "status": "failed", "message": "The kernel died."})
    telemetry({"type": "kernel", "status": "failed", "message": "The kernel died."})

    events = read(log)
    passed, failed = of_type(events, "cell_run")
    assert passed["lab"] == "2.2-monitoring/day2_workspace.py" and passed["exercise"] == "2.2.1"
    assert passed["ok"] and passed["tests"] == [{"name": "test_monitor", "passed": True}]
    assert passed["by"] == "participant" and passed["duration_s"] >= 0
    assert not failed["ok"] and failed["exercise"] == "2.2.1a" and failed["error"] == {"type": "Boom"}
    assert len(of_type(events, "cell_edited")) == 1, "edits to one cell are recorded once a minute"
    assert of_type(events, "kernel_failed") == [of_type(events, "kernel_failed")[0]]
    assert "print" not in json.dumps(events).replace("print edited", ""), "no code is recorded"


async def test_a_cancelled_queued_run_is_not_recorded_as_a_run(tmp_path, log):
    lab = await Lab(tmp_path, text=LAB).start()
    telemetry = LabTelemetry(log, lab.session, "day2_workspace.py")
    cell = lab.session.notebook.cells[3].id
    last_run = {"type": "cell_run", "id": cell, "run_ok": True, "run_started_at": None}

    telemetry({**last_run, "status": "queued"})
    telemetry({**last_run, "status": "idle"})  # taken off the queue: still shows its last run
    assert not log.path.exists() or of_type(read(log), "cell_run") == []

    telemetry({**last_run, "status": "running"})
    telemetry({**last_run, "status": "idle"})
    assert len(of_type(read(log), "cell_run")) == 1


async def test_prompts_and_the_assistants_turns_are_recorded(tmp_path, log):
    lab = await Lab(tmp_path, text=LAB).start()
    telemetry = LabTelemetry(log, lab.session, "day2_workspace.py")
    ids = [cell.id for cell in lab.session.notebook.cells]

    def item(**fields):
        telemetry({"type": "chat_item", "item": fields})

    item(id="m1", kind="user", text="Why does my monitor score everything 0?", cell=ids[3])
    item(id="m1", kind="user", text="Why does my monitor score everything 0?", cell=ids[3])  # sent again
    item(id="m2", kind="tool", name="read_cells", status="running")
    item(id="m2", kind="tool", name="read_cells", status="ok", result="…")
    item(
        id="m3",
        kind="tool",
        name="Bash",
        status="error",
        result="Permission for this action was denied by the Claude Code auto mode classifier. Reason: …",
    )
    item(id="m4", kind="assistant", text="Your prompt never asks for a score.")
    item(id="m5", kind="turn_end", duration_ms=8100, cost_usd=0.07, interrupted=False)

    events = read(log)
    [prompt] = of_type(events, "assistant_prompt")
    assert prompt["text"] == "Why does my monitor score everything 0?" and prompt["exercise"] == "2.2.1"
    [turn] = of_type(events, "assistant_turn")
    assert turn["tools"] == {"read_cells": 1, "Bash": 1} and turn["denials"] == 1 and turn["tool_errors"] == 1
    assert turn["cost_usd"] == 0.07 and turn["duration_s"] == 8.1
    assert "never asks for a score" not in log.path.read_text(), "the assistant's answers are not recorded"


# ---- through the server ----


def test_help_hints_tabs_and_the_lab_opened_are_recorded(tmp_path, log):
    from aisb_workspace.core.files import LabFiles
    from aisb_workspace.core.session import Delays, LabSession

    from .fakes import FakeKernel

    path = tmp_path / "day2_workspace.py"
    path.write_text(LAB)
    session = LabSession.open(LabFiles(path), FakeKernel(), delays=Delays(save=0, lint=0, output=0))

    def no_other_lab(lab_path):
        raise AssertionError("no other lab is opened")

    workspace = Workspace(session.files.root, no_other_lab, OpenLab(session, assistant=None), events=log)
    exercise_cell = session.notebook.cells[3].id
    with (
        TestClient(create_app(workspace, static_dir=tmp_path), base_url="http://localhost:8765") as client,
        client.websocket_connect("ws://localhost:8765/ws") as page,
    ):
        for number, (op, fields) in enumerate(
            [
                ("reset_cell", {"id": exercise_cell}),
                ("hint_opened", {"cell": exercise_cell, "summary": "Hint 1"}),
            ],
            1,
        ):
            page.send_json({"op": op, "req": number, **fields})
            while (reply := page.receive_json())["type"] != "reply":
                pass
            assert "error" not in reply, reply

    events = read(log)
    kinds = [event["type"] for event in events]
    assert kinds[0] == "workspace_started" and kinds[-1] == "workspace_stopped"
    assert of_type(events, "lab_opened")[0]["lab"] == "day2_workspace.py"
    assert of_type(events, "cell_reset")[0]["exercise"] == "2.2.1"
    assert (
        of_type(events, "hint_opened")[0] | {"summary": "Hint 1", "exercise": "2.2.1"}
        == of_type(events, "hint_opened")[0]
    )
    assert [event["count"] for event in of_type(events, "tabs")] == [1, 0]
