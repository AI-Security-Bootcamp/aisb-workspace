import asyncio

import pytest

from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import CellLocked, Delays, EditConflict, LabSession, SolutionNotPlaced
from aisb_workspace.labfile import FormError

from .fakes import FakeClock, FakeKernel

LAB = """\
# %% [markdown]
# Instructions

# %% Settings
LIMIT = 5  # @param

# %% exercise="double"
def double(x):
    pass


# %%
print one

# %% [markdown] editable=true
# Your notes
"""

SOLUTIONS = """\
def double(x):
    if "SOLUTION":
        return x * 2
    else:
        pass
"""


class Lab:
    """A session on a temporary lab file, with the events it broadcast."""

    def __init__(self, tmp_path, text=LAB, kernel=None, **options):
        path = tmp_path / "day1_workspace.py"
        path.write_text(text)
        (tmp_path / "day1_solution.py").write_text(SOLUTIONS)
        self.path = path
        self.kernel = kernel or FakeKernel()
        self.clock = FakeClock()

        async def no_findings(cells):
            return {}

        options.setdefault("linter", no_findings)
        options.setdefault("delays", Delays(save=0, lint=0, output=0, remember_outputs=0))
        self.session = LabSession.open(LabFiles(path), self.kernel, clock=self.clock, **options)
        self.events = []

    async def start(self):
        await self.session.start()
        self.session.subscribe(self.events.append)
        return self

    def cell(self, cell_id):
        return self.session.notebook.get(cell_id)

    def of_type(self, event_type):
        return [event for event in self.events if event["type"] == event_type]


@pytest.fixture
async def lab(tmp_path):
    return await Lab(tmp_path).start()


async def running(lab, cell_id):
    """Let the event loop turn until the cell has started running."""
    while lab.cell(cell_id).status != "running":
        await asyncio.sleep(0)


# ---- editing ----


async def test_edit_is_broadcast_saved_and_undoable(lab):
    lab.session.set_source("c04", "print two", "participant", origin="tab1")
    await lab.session.settle()

    event = lab.of_type("cell_source")[0]
    assert (event["id"], event["source"], event["origin"], event["can_undo"]) == (
        "c04",
        "print two",
        "tab1",
        True,
    )
    assert "print two" in lab.path.read_text()

    lab.session.undo()
    await lab.session.settle()
    assert lab.cell("c04").source == "print one"
    assert "print one" in lab.path.read_text()

    lab.session.redo()
    assert lab.cell("c04").source == "print two"


async def test_typing_in_one_cell_is_one_undo_step(lab):
    lab.session.set_source("c04", "p", "participant")
    lab.clock.time += 0.5
    lab.session.set_source("c04", "pr", "participant")

    lab.session.undo()

    assert lab.cell("c04").source == "print one"


async def test_instruction_cells_are_locked_but_answer_cells_are_not(lab):
    with pytest.raises(CellLocked):
        lab.session.set_source("c01", "changed", "participant")
    with pytest.raises(CellLocked):
        lab.session.delete_cell("c01")
    with pytest.raises(CellLocked):
        lab.session.move_cell("c01", 1)

    lab.session.set_source("c05", "My answer", "participant")
    assert lab.cell("c05").source == "My answer"


async def test_authoring_mode_unlocks_instructions(tmp_path):
    lab = await Lab(tmp_path, authoring=True).start()

    lab.session.set_source("c01", "New instructions", "participant")

    assert lab.cell("c01").source == "New instructions"


async def test_structure_changes_are_undoable(lab):
    added = lab.session.insert_cell("print new", "code", after="c02", actor="participant")
    lab.session.move_cell(added.id, 1)
    lab.session.delete_cell("c04")
    assert [c.id for c in lab.session.notebook.cells] == ["c01", "c02", "c03", added.id, "c05"]

    for _ in range(3):
        lab.session.undo()

    assert [c.id for c in lab.session.notebook.cells] == ["c01", "c02", "c03", "c04", "c05"]


async def test_form_field_edit_rewrites_the_source(lab):
    lab.session.set_form_field("c02", "LIMIT", 9, "participant")

    assert lab.cell("c02").source == "LIMIT = 9  # @param"
    assert lab.of_type("cell_source")[0]["form"]["fields"][0]["value"] == 9
    with pytest.raises(FormError):
        lab.session.set_form_field("c02", "LIMIT", "many", "participant")


# ---- review of the assistant's edits ----


async def test_assistant_edit_waits_for_review_and_can_be_reverted(lab):
    lab.session.set_source("c04", "print a", "assistant")
    lab.session.set_source("c04", "print b", "assistant")
    assert lab.cell("c04").review_baseline == "print one"

    lab.session.resolve_review("c04", keep=False)

    assert (lab.cell("c04").source, lab.cell("c04").review_baseline) == ("print one", None)


async def test_keeping_an_assistant_edit_clears_the_review(lab):
    lab.session.set_source("c04", "print a", "assistant")

    lab.session.resolve_review("c04", keep=True)

    assert (lab.cell("c04").source, lab.cell("c04").review_baseline) == ("print a", None)


async def test_reverting_a_cell_the_assistant_added_removes_it(lab):
    added = lab.session.insert_cell("print scratch", "code", after=None, actor="assistant")
    assert added.review_baseline == ""

    lab.session.resolve_review(added.id, keep=False)

    assert added.id not in [c.id for c in lab.session.notebook.cells]


async def test_keep_all_clears_every_review(lab):
    lab.session.set_source("c04", "print a", "assistant")
    lab.session.insert_cell("print b", "code", after=None, actor="assistant")

    lab.session.keep_all_reviews()

    assert all(c.review_baseline is None for c in lab.session.notebook.cells)


# ---- running ----


async def test_run_records_output_and_state(lab):
    assert await lab.session.run_cells(["c04"], "participant")
    await lab.session.settle()

    cell = lab.cell("c04")
    assert cell.outputs == [{"output_type": "stream", "name": "stdout", "text": "one\n"}]
    assert (cell.run_ok, cell.is_up_to_date, cell.execution_count, cell.run_by) == (
        True,
        True,
        1,
        "participant",
    )
    assert [e["status"] for e in lab.of_type("cell_run")] == ["queued", "running", "idle"]
    assert [e["status"] for e in lab.of_type("kernel")] == ["busy", "idle"]
    changes = [change["kind"] for event in lab.of_type("cell_output") for change in event["changes"]]
    assert changes == ["clear", "append"]


async def test_a_failing_cell_stops_the_cells_queued_behind_it(lab):
    lab.session.set_source("c02", "fail", "participant")

    assert not await lab.session.run_cells(["c02", "c04"], "participant")

    assert lab.cell("c02").run_ok is False
    assert (lab.cell("c04").status, lab.cell("c04").run_ok) == ("idle", None)
    assert lab.kernel.executed == ["fail"]


async def test_output_bursts_are_sent_as_one_change(tmp_path):
    hold_output = Delays(save=0, lint=0, output=60)  # nothing is sent until the run ends
    lab = await Lab(tmp_path, text="# %%\nprint a\nprint b\nprint c\n", delays=hold_output).start()

    await lab.session.run_cells(["c01"], "participant")

    events = lab.of_type("cell_output")
    assert events[-1]["changes"] == [
        {"kind": "append", "output": {"output_type": "stream", "name": "stdout", "text": "a\n"}},
        {"kind": "append_text", "index": 0, "text": "b\nc\n"},
    ]


async def test_display_update_reaches_the_cell_that_owns_the_display(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nshow bar 0%\n\n# %%\nupdate bar 100%\n").start()

    await lab.session.run_cells(["c01", "c02"], "participant")

    assert lab.cell("c01").outputs[0]["data"] == {"text/plain": "100%"}
    assert lab.cell("c02").outputs == []


async def test_input_request_is_answered(tmp_path):
    lab = await Lab(tmp_path, text="# %%\ninput Name?\n").start()

    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    while not lab.of_type("input_request"):
        await asyncio.sleep(0)
    assert lab.of_type("input_request")[0]["prompt"] == "Name?"
    waiting = lab.session.snapshot()["input_request"]
    assert (waiting["id"], waiting["prompt"]) == ("c01", "Name?")  # a tab that connects now can still ask

    lab.session.answer_input("Ada")
    await run

    assert lab.cell("c01").outputs[0]["text"] == "Ada\n"
    assert lab.session.snapshot()["input_request"] is None


async def test_cells_wait_their_turn_as_queued(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint after\n").start()

    run = asyncio.ensure_future(lab.session.run_cells(["c01", "c02"], "participant"))
    await running(lab, "c01")
    assert lab.cell("c02").status == "queued"

    lab.kernel.gate.set()
    await run
    assert (lab.cell("c01").status, lab.cell("c02").status) == ("idle", "idle")


async def test_restart_forgets_runs_and_outputs(lab):
    await lab.session.run_cells(["c04"], "participant")

    await lab.session.restart_kernel()

    cell = lab.cell("c04")
    assert (cell.outputs, cell.run_ok, cell.executed_source, cell.execution_count) == ([], None, None, None)
    assert lab.of_type("kernel")[-1]["status"] == "idle"


async def test_kernel_that_cannot_start_is_reported_not_raised(tmp_path):
    lab = await Lab(tmp_path, kernel=FakeKernel(fail_to_start=True)).start()

    assert lab.session.snapshot()["kernel"] == {"status": "failed", "message": "no ipykernel"}


# ---- run above ----


async def test_run_above_runs_what_is_needed_and_not_the_cell_itself(lab):
    await lab.session.run_above("c04", "participant")

    assert lab.kernel.executed == [lab.cell("c02").source, lab.cell("c03").source]
    assert lab.cell("c04").run_ok is None


async def test_run_above_skips_cells_that_are_up_to_date(lab):
    await lab.session.run_above("c04", "participant")
    lab.kernel.executed.clear()

    await lab.session.run_above("c04", "participant")

    assert lab.kernel.executed == []


async def test_editing_a_cell_makes_it_and_everything_below_stale(lab):
    await lab.session.run_above("c04", "participant")
    lab.session.set_source("c02", "LIMIT = 6  # @param", "participant")

    assert lab.session.stale_cells_above("c04") == ["c02", "c03"]


async def test_rerunning_an_earlier_cell_makes_later_cells_stale(lab):
    await lab.session.run_above("c04", "participant")
    await lab.session.run_cells(["c02"], "participant")

    assert lab.session.stale_cells_above("c04") == ["c03"]


async def test_a_failed_cell_is_stale(lab):
    lab.session.set_source("c02", "fail", "participant")
    await lab.session.run_above("c04", "participant")

    assert lab.session.stale_cells_above("c04") == ["c02", "c03"]


# ---- reference solutions ----


async def test_solution_comes_from_the_solutions_file_by_exercise_name(lab):
    assert lab.session.solution_for("c03") == "def double(x):\n    return x * 2"
    assert lab.session.solution_for("c04") is None
    cells = {cell["id"]: cell["has_solution"] for cell in lab.session.snapshot()["cells"]}
    assert cells == {"c01": False, "c02": False, "c03": True, "c04": False, "c05": False}


async def test_solution_can_be_switched_off_per_exercise(tmp_path):
    lab = await Lab(
        tmp_path, text='# %% exercise="double" solution=false\ndef double(x):\n    pass\n'
    ).start()

    assert lab.session.solution_for("c01") is None


async def test_apply_solution_replaces_only_the_definition(tmp_path):
    lab = await Lab(
        tmp_path, text='# %% exercise="double"\ndef double(x):\n    pass\n\n\ncheck(double)\n'
    ).start()

    lab.session.apply_solution("c01")

    assert lab.cell("c01").source == "def double(x):\n    return x * 2\n\n\ncheck(double)"
    lab.session.undo()
    assert "pass" in lab.cell("c01").source


async def test_a_solution_with_nothing_to_replace_is_refused_and_the_cell_kept(tmp_path):
    attempt = '# %% exercise="double"\ndef twice(x):\n    return x *\n'
    lab = await Lab(tmp_path, text=attempt).start()

    with pytest.raises(SolutionNotPlaced, match="not put in the cell: the code has a syntax error"):
        lab.session.apply_solution("c01")
    assert lab.cell("c01").source == "def twice(x):\n    return x *"


async def test_text_solution_from_a_file_fills_the_text_field(tmp_path):
    (tmp_path / "reference_prompt.txt").write_text("Flag anything odd.\nScore 0-10.\n")
    text = (
        '# %% exercise="prompt" solution="reference_prompt.txt"\nPROMPT = "todo"  # @param {type: "text"}\n'
    )
    lab = await Lab(tmp_path, text=text).start()

    assert lab.session.solution_for("c01") == "Flag anything odd.\nScore 0-10."
    lab.session.apply_solution("c01")

    assert (
        lab.session.snapshot()["cells"][0]["form"]["fields"][0]["value"] == "Flag anything odd.\nScore 0-10."
    )


# ---- saving, linting, files ----


async def test_opening_and_closing_a_lab_does_not_rewrite_the_file(lab):
    before = lab.path.stat().st_mtime_ns

    await lab.session.settle()

    assert lab.path.stat().st_mtime_ns == before
    assert not lab.of_type("saved")


async def test_lint_findings_are_broadcast_when_they_change(tmp_path):
    async def one_finding(cells):
        return {"c04": [{"line": 0, "message": "undefined name"}]}

    lab = await Lab(tmp_path, linter=one_finding).start()

    lab.session.set_source("c04", "prnt one", "participant")
    await lab.session.settle()
    lab.session.set_source("c04", "prnt two", "participant")
    await lab.session.settle()

    assert len(lab.of_type("diagnostics")) == 1


async def test_listed_files_can_be_read(tmp_path):
    (tmp_path / "utils.py").write_text("HELPER = 1\n")
    lab = await Lab(tmp_path, text="# ---\n# aisb:\n#   files: [utils.py]\n# ---\n\n# %%\nprint x\n").start()

    assert lab.session.snapshot()["files"] == [{"path": "utils.py", "name": "utils.py"}]
    shown = lab.session.read_file("utils.py")
    assert (shown["name"], shown["text"]) == ("utils.py", "HELPER = 1\n")
    with pytest.raises(OSError):
        lab.session.read_file("missing.py")


async def test_a_file_the_viewer_has_is_sent_again_only_once_it_changed(tmp_path):
    """The viewer asks every two seconds: an unchanged file, a large log say, is not sent each time."""
    helper = tmp_path / "utils.py"
    helper.write_text("HELPER = 1\n")
    lab = Lab(tmp_path)
    stamp = lab.session.read_file("utils.py")["stamp"]

    assert lab.session.read_file("utils.py", if_changed=stamp) == {"unchanged": True}
    helper.write_text("HELPER = 22\n")
    changed = lab.session.read_file("utils.py", if_changed=stamp)
    assert changed["text"] == "HELPER = 22\n" and changed["stamp"] != stamp
    helper.unlink()
    with pytest.raises(OSError):  # the viewer shows the error, and reads in full once it is back
        lab.session.read_file("utils.py", if_changed=changed["stamp"])


async def test_a_run_requested_while_the_kernel_starts_waits_for_it(tmp_path):
    lab = Lab(tmp_path)

    run = asyncio.ensure_future(lab.session.run_cells(["c04"], "participant"))
    await asyncio.sleep(0)
    assert lab.cell("c04").status == "queued"

    await lab.session.start()

    assert await run


async def test_runs_fail_fast_when_the_kernel_could_not_start(tmp_path):
    lab = await Lab(tmp_path, kernel=FakeKernel(fail_to_start=True)).start()

    assert not await lab.session.run_cells(["c04"], "participant")
    assert lab.cell("c04").status == "idle"


async def test_a_started_run_outlives_whoever_asked_for_it(tmp_path):
    """The assistant's Stop cancels its tool call; the cell runs on until the kernel says otherwise."""
    lab = await Lab(tmp_path, text="# %%\nwait\n").start()
    asked = asyncio.ensure_future(lab.session.run_cell("c01", "assistant"))
    await running(lab, "c01")

    asked.cancel()
    await asyncio.gather(asked, return_exceptions=True)
    assert lab.cell("c01").status == "running"

    await lab.session.interrupt(only="assistant")
    while lab.cell("c01").status == "running":
        await asyncio.sleep(0)
    last = lab.of_type("cell_run")[-1]
    assert (last["status"], last["run_ok"]) == ("idle", False)
    assert lab.cell("c01").outputs[0]["ename"] == "KeyboardInterrupt"
    assert lab.of_type("kernel")[-1]["status"] == "idle"


async def test_output_captured_by_a_widget_is_not_shown_in_the_cell(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nprint before\ncapture out\nprint inside\n").start()

    await lab.session.run_cells(["c01"], "participant")

    assert lab.cell("c01").outputs == [{"output_type": "stream", "name": "stdout", "text": "before\n"}]
    widget_updates = [e for e in lab.of_type("comm") if e["content"]["data"].get("method") == "update"]
    assert widget_updates[-1]["content"]["data"]["state"]["outputs"][0]["text"] == "inside\n"


async def test_a_waiting_clear_replaces_output_without_an_empty_moment(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nprint frame1\nredraw\nprint frame2\n").start()

    await lab.session.run_cells(["c01"], "participant")

    assert [o["text"] for o in lab.cell("c01").outputs] == ["frame2\n"]


# ---- where a name is defined ----


async def test_locate_asks_the_kernel_about_the_name_under_the_cursor(lab, tmp_path):
    helper = tmp_path / "utils.py"
    helper.write_text("def score(): ...\n")
    lab.kernel.evaluation = {"path": repr(str(helper)), "line": "1"}

    code = "result = utils.score(x)"
    found = await lab.session.editor.locate(code, code.index("score") + 2)

    assert found == {"path": str(helper), "line": 1}
    assert "utils.score" in lab.kernel.evaluated["path"]


@pytest.mark.parametrize(
    ("code", "cursor", "evaluation"),
    [
        ("x = 1 + 2", 6, {}),
        ("double(2)", 3, {"path": None, "line": None}),
        ("double(2)", 3, {"path": "'<ipython-input-1>'", "line": "1"}),
    ],
    ids=["not on a name", "the kernel cannot find it", "defined in the lab itself"],
)
async def test_locate_gives_nothing_when_there_is_no_file_to_open(lab, code, cursor, evaluation):
    lab.kernel.evaluation = evaluation

    assert await lab.session.editor.locate(code, cursor) == {}


# ---- whose turn it is ----


async def test_a_run_that_has_not_started_is_dropped_with_whoever_asked_for_it(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint later\n").start()
    first = asyncio.ensure_future(lab.session.run_cell("c01", "participant"))
    await running(lab, "c01")
    asked = asyncio.ensure_future(lab.session.run_cell("c02", "assistant"))
    await asyncio.sleep(0)

    asked.cancel()
    await asyncio.gather(asked, return_exceptions=True)
    lab.kernel.gate.set()
    await first

    assert lab.kernel.executed == ["wait"]
    assert lab.cell("c02").status == "idle"


async def test_asking_again_for_a_running_cell_does_not_break_the_batch_it_is_in(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint two\n").start()
    batch = asyncio.ensure_future(lab.session.run_cells(["c01", "c02"], "participant"))
    await running(lab, "c01")

    again = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await asyncio.sleep(0)
    assert lab.cell("c01").status == "running"  # not shown as queued while it runs

    lab.kernel.gate.set()
    assert await batch and await again
    assert lab.cell("c02").run_ok is True


async def test_interrupt_also_drops_the_runs_waiting_their_turn(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint two\n").start()
    first = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")
    second = asyncio.ensure_future(lab.session.run_cells(["c02"], "participant"))
    await asyncio.sleep(0)

    await lab.session.interrupt()

    assert not await first and not await second
    assert lab.kernel.executed == ["wait"]
    assert (lab.cell("c02").status, lab.cell("c02").run_ok) == ("idle", None)


async def test_stop_drops_the_rest_of_run_all_even_if_the_stopped_cell_catches_it(tmp_path):
    lab = await Lab(tmp_path, text="# %%\ncatch\n\n# %%\nprint two\n").start()
    run_all = asyncio.ensure_future(lab.session.run_all("participant"))
    await running(lab, "c01")

    await lab.session.interrupt()  # the first cell catches KeyboardInterrupt and ends "ok"

    await run_all
    assert lab.kernel.executed == ["catch"], "the second cell must not run after Stop"
    assert lab.cell("c02").status == "idle"


async def test_a_cell_deleted_while_it_waits_does_not_run_and_run_all_goes_on(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint two\n\n# %%\nprint three\n").start()
    run_all = asyncio.ensure_future(lab.session.run_all("participant"))
    await running(lab, "c01")

    lab.session.delete_cell("c02")
    lab.kernel.gate.set()

    assert await run_all
    assert lab.kernel.executed == ["wait", "print three"], "the deleted cell's code must not run"


async def test_reverting_a_cell_the_assistant_is_running_interrupts_it(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nprint one\n").start()
    added = lab.session.insert_cell("wait", "code", "c01", "assistant")
    run = asyncio.ensure_future(lab.session.run_cell(added.id, "assistant"))
    await running(lab, added.id)

    lab.session.resolve_review(added.id, keep=False)
    for _ in range(5):
        await asyncio.sleep(0)

    assert lab.kernel.interrupted == 1, "a reverted cell must not go on running unseen"
    lab.kernel.gate.set()  # lets the run end even if it was not interrupted
    assert await run == "failed"


async def test_undoing_the_delete_of_a_running_cell_brings_back_its_run(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nprint one\ncatch\nprint two\n").start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")
    cell = lab.cell("c01")

    lab.session.delete_cell("c01")
    lab.session.undo()
    lab.kernel.gate.set()  # lets the run end even if it was not interrupted
    await run

    assert lab.cell("c01") is cell, "the cell that ran, not a new one without its outputs"
    assert lab.cell("c01").outputs == [{"output_type": "stream", "name": "stdout", "text": "one\ntwo\n"}]
    assert lab.cell("c01").status == "idle"


async def test_output_waiting_to_be_sent_is_not_shown_twice_after_a_snapshot(tmp_path):
    delays = Delays(save=0, lint=0, output=0.05, remember_outputs=0)  # output is sent 50 ms late
    lab = await Lab(tmp_path, text="# %%\nprint one\nwait\nprint two\n", delays=delays).start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")
    await asyncio.sleep(0)  # "one" is in the cell's outputs, but not sent yet

    lab.session.insert_cell("", "code", None, "participant")  # a partner adds a cell: a snapshot
    lab.kernel.gate.set()
    await run

    # What a browser shows: the last snapshot, then the output changes sent after it.
    last = max(i for i, event in enumerate(lab.events) if event["type"] == "notebook")
    shown = next(c for c in lab.events[last]["cells"] if c["id"] == "c01")["outputs"]
    for event in lab.events[last + 1 :]:
        if event["type"] == "cell_output" and event["id"] == "c01":
            for change in event["changes"]:
                assert change["kind"] == "append_text", change
                shown[change["index"]]["text"] += change["text"]
    one_and_two = [{"output_type": "stream", "name": "stdout", "text": "one\ntwo\n"}]
    assert shown == lab.cell("c01").outputs == one_and_two


async def test_a_display_redrawn_many_times_between_sends_is_sent_once(tmp_path):
    delays = Delays(save=0, lint=0, output=0.05, remember_outputs=0)
    lab = await Lab(tmp_path, text="# %%\nshow d a\nupdate d b\nupdate d c\nwait\n", delays=delays).start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")
    await asyncio.sleep(0.08)

    sent = [change for event in lab.of_type("cell_output") for change in event["changes"]]
    assert [change["kind"] for change in sent] == ["clear", "append", "replace"]
    assert sent[-1]["output"]["data"] == {"text/plain": "c"}, "only the last drawing is sent"
    lab.kernel.gate.set()
    await run


async def test_the_assistants_interrupt_leaves_the_participants_run_alone(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n").start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")

    await lab.session.interrupt(only="assistant")

    assert lab.kernel.interrupted == 0 and lab.cell("c01").status == "running"
    lab.kernel.gate.set()
    assert await run


async def test_a_time_limit_counts_from_the_start_of_the_run_and_interrupts_it(tmp_path):
    lab = await Lab(tmp_path, text="# %%\ninput Name?\n\n# %%\nwait\n").start()
    participants = asyncio.ensure_future(lab.session.run_cell("c01", "participant"))
    await running(lab, "c01")
    assistants = asyncio.ensure_future(lab.session.run_cell("c02", "assistant", time_limit=0))
    for _ in range(20):  # however long the assistant's cell waits its turn, nothing is interrupted
        await asyncio.sleep(0)
    assert lab.kernel.interrupted == 0 and not assistants.done()

    lab.session.answer_input("Ada")
    assert await participants == "ok"

    assert await assistants == "timed_out"
    assert lab.kernel.interrupted == 1
    assert lab.cell("c02").outputs[0]["ename"] == "KeyboardInterrupt"


async def test_closing_a_lab_while_its_kernel_starts_stops_that_kernel(tmp_path):
    lab = Lab(tmp_path)
    lab.kernel.start_gate = asyncio.Event()
    starting = asyncio.ensure_future(lab.session.start())
    await asyncio.sleep(0)

    closing = asyncio.ensure_future(lab.session.close())
    await asyncio.sleep(0)
    lab.kernel.start_gate.set()  # the start finishes after the lab was closed
    await asyncio.gather(starting, closing)

    assert lab.kernel.started == 1 and not lab.kernel.running, "no kernel left running for a closed lab"


async def test_a_start_that_begins_after_the_lab_closed_starts_no_kernel(tmp_path):
    """The lab is closed (another one opened) before its spawned start got to run."""
    lab = Lab(tmp_path)
    await lab.session.close()
    await lab.session.start()

    assert lab.kernel.started == 0 and not lab.kernel.running


async def test_closing_stops_the_kernel_even_if_the_outputs_cannot_be_kept(tmp_path, monkeypatch):
    delays = Delays(save=0, lint=0, output=0, remember_outputs=60)  # still to be written at close
    lab = await Lab(tmp_path, text="# %%\nprint one\n", delays=delays).start()
    await lab.session.run_cells(["c01"], "participant")

    def disk_full(name, data):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(lab.session.files, "write_state", disk_full)
    await lab.session.close()

    assert not lab.kernel.running


# ---- the kernel going away ----


async def test_a_kernel_that_dies_is_reported_and_ends_the_running_cell(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n").start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")

    lab.kernel.on_death()  # what the real kernel does when its process ends
    await lab.kernel.restart()  # ... and its pending requests are abandoned

    assert not await run
    assert lab.session.kernel_status == "failed" and "Restart" in lab.session.kernel_message
    assert not await lab.session.run_cells(["c01"], "participant")


async def test_restart_drops_queued_runs_and_a_second_restart_is_ignored(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n\n# %%\nprint two\n").start()
    first = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")
    second = asyncio.ensure_future(lab.session.run_cells(["c02"], "participant"))
    await asyncio.sleep(0)

    await asyncio.gather(lab.session.restart_kernel(), lab.session.restart_kernel())

    assert not await first and not await second
    assert lab.kernel.started == 2  # the first start, and one restart
    assert lab.kernel.executed == ["wait"]
    assert [e["status"] for e in lab.of_type("kernel")][-2:] == ["restarting", "idle"]


async def test_editor_help_answers_nothing_at_once_while_a_cell_runs(tmp_path):
    lab = await Lab(tmp_path, text="# %%\nwait\n").start()
    run = asyncio.ensure_future(lab.session.run_cells(["c01"], "participant"))
    await running(lab, "c01")

    assert (await lab.session.editor.complete("pri", 3))["matches"] == []
    assert await lab.session.editor.inspect("print", 2) == {"found": False}

    lab.kernel.gate.set()
    await run
    assert (await lab.session.editor.complete("pri", 3))["matches"] == ["print"]


async def test_nothing_is_completed_with_only_spaces_before_the_cursor(lab):
    """IPython's completer fails on such a line, printing a traceback; the kernel is not asked."""
    asked = []
    complete = lab.kernel.complete

    async def counting(code, cursor):
        asked.append((code, cursor))
        return await complete(code, cursor)

    lab.kernel.complete = counting
    for code in ("", "    ", "def f():\n    ", "x = 1\n\t"):
        assert (await lab.session.editor.complete(code, len(code)))["matches"] == []
    assert asked == []

    assert (await lab.session.editor.complete("def f():\n    pri", 16))["matches"] == ["print"]
    assert asked == [("def f():\n    pri", 16)]


# ---- text cells and reviews ----


async def test_a_text_cell_the_participant_adds_stays_theirs_when_the_lab_is_reopened(tmp_path):
    lab = await Lab(tmp_path).start()
    lab.session.insert_cell("My notes", "markdown", after=None, actor="participant")
    await lab.session.settle()

    reopened = await Lab(tmp_path, text=lab.path.read_text()).start()

    assert reopened.session.notebook.cells[-1].locked is False


async def test_reverting_the_assistants_edit_to_an_empty_cell_empties_it_again(tmp_path):
    text = '# %% [markdown] editable=true placeholder="Your answer"\n\n# %%\nprint x\n'
    lab = await Lab(tmp_path, text=text).start()
    lab.session.set_source("c01", "An answer the assistant wrote", "assistant")
    assert lab.session.snapshot()["cells"][0]["review_added"] is False

    lab.session.resolve_review("c01", keep=False)

    assert [cell.id for cell in lab.session.notebook.cells] == ["c01", "c02"]
    assert lab.cell("c01").source == ""


async def test_undo_and_redo_say_what_they_changed_and_who_asked(lab):
    lab.session.set_source("c04", "print two", "participant")
    lab.session.delete_cell("c05")

    lab.session.undo(by="tab2")
    lab.session.undo(by="tab2")
    lab.session.redo(by="tab1")

    assert lab.of_type("undone") == [
        {"type": "undone", "direction": "undo", "by": "tab2", "changed": [], "added": ["c05"], "removed": 0},
        {"type": "undone", "direction": "undo", "by": "tab2", "changed": ["c04"], "added": [], "removed": 0},
        {"type": "undone", "direction": "redo", "by": "tab1", "changed": ["c04"], "added": [], "removed": 0},
    ]


# ---- saving ----


async def test_a_lab_file_rewritten_with_the_same_content_is_still_saved(lab):
    """`git pull --autostash` puts the participant's edits back with a new modification time."""
    lab.session.set_source("c04", "print two", "participant")
    await lab.session.settle()
    saved = lab.path.read_text()
    lab.path.write_text("stashed away")
    lab.path.write_text(saved)

    lab.session.set_source("c04", "print three", "participant")
    await lab.session.settle()

    assert "print three" in lab.path.read_text()
    assert not lab.of_type("save_failed")


async def test_text_the_file_cannot_hold_is_reported_not_silently_left_unsaved(lab):
    """A lone surrogate (from a browser's JSON) makes writing raise UnicodeEncodeError, a ValueError."""
    lab.session.set_source("c04", "print('\ud83d')", "participant")
    await lab.session.settle()

    assert "could not be saved" in lab.of_type("save_failed")[0]["message"]


async def test_a_failed_save_is_reported_and_the_next_one_can_succeed(lab, monkeypatch):
    def disk_full(text):
        raise OSError("No space left on device")

    real_write = lab.session.files.write_lab
    monkeypatch.setattr(lab.session.files, "write_lab", disk_full)
    lab.session.set_source("c04", "print two", "participant")
    await lab.session.settle()
    assert "No space left" in lab.of_type("save_failed")[0]["message"]

    monkeypatch.setattr(lab.session.files, "write_lab", real_write)
    lab.session.set_source("c04", "print three", "participant")
    await lab.session.settle()

    assert "print three" in lab.path.read_text()
    assert lab.session.snapshot()["save_problem"] == ""


# ---- two people typing in one cell ----


async def test_an_edit_made_from_an_older_source_is_merged_into_the_current_one(lab):
    lab.session.set_source("c04", "print one\nprint('from A')", "participant", origin="tab1")

    # B typed at the start, from the source before A's edit.
    lab.session.set_source("c04", "# B\nprint one", "participant", origin="tab2", base="print one")

    assert lab.cell("c04").source == "# B\nprint one\nprint('from A')"


async def test_where_both_changed_the_same_text_the_first_edit_is_kept(lab):
    """The later edit is refused: its page has already offered its author the text back."""
    lab.session.set_source("c04", "print 'A'", "participant", origin="tab1")

    with pytest.raises(EditConflict):
        lab.session.set_source("c04", "print 'B'", "participant", origin="tab2", base="print one")

    assert lab.cell("c04").source == "print 'A'"


async def test_both_adding_a_line_at_the_end_keeps_the_first_whole(lab):
    """The review's case: two appends at one place cannot be merged; nothing of the first is lost."""
    lab.session.set_source("c04", "print one\n# A note", "participant", origin="tab1")

    with pytest.raises(EditConflict):
        lab.session.set_source("c04", "print one\n# B note", "participant", origin="tab2", base="print one")

    assert lab.cell("c04").source == "print one\n# A note"
