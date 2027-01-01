"""What Workspace remembers when it is stopped and started again."""

import pytest

from aisb_workspace.assistant import agent
from aisb_workspace.assistant.agent import Assistant
from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.session import Delays, LabSession

from .fakes import FakeKernel

LAB = """\
# %% exercise="double"
def double(x):
    pass


# %%
print one

# %%
print two
"""


async def open_lab(path):
    async def no_findings(cells):
        return {}

    delays = Delays(save=0, lint=0, output=0, remember_outputs=0)
    session = LabSession.open(LabFiles(path), FakeKernel(), delays=delays, linter=no_findings)
    await session.start()
    return session


async def test_outputs_are_shown_again_as_old_after_a_restart_of_workspace(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    await first.run_cells(["c02", "c03"], "participant")
    first.set_source("c03", "print changed", "participant")
    await first.close()

    second = await open_lab(path)

    kept, edited = second.notebook.get("c02"), second.notebook.get("c03")
    assert kept.outputs[0]["text"] == "one\n"
    assert kept.outputs_are_old and kept.run_ok is None and kept.executed_source is None
    # The edited cell's output belonged to code that is no longer there.
    assert edited.outputs == [] and not edited.outputs_are_old

    await second.run_cells(["c02"], "participant")
    assert not kept.outputs_are_old


async def test_old_outputs_are_not_moved_to_code_edited_after_a_restart(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    await first.run_cells(["c02"], "participant")
    await first.close()
    second = await open_lab(path)
    second.set_source("c02", "print changed", "participant")  # the old output still shows
    await second.run_cells(["c03"], "participant")  # outputs are remembered after a run
    await second.close()

    third = await open_lab(path)

    # The output of `print one` is not shown under `print changed`, as if that code had made it.
    assert third.notebook.get("c02").outputs == []


async def test_outputs_come_back_for_a_cell_typed_with_a_final_newline(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    first.set_source("c03", "print two\n", "participant")  # the file keeps "print two"
    await first.run_cells(["c03"], "participant")
    await first.close()

    second = await open_lab(path)

    assert second.notebook.get("c03").outputs[0]["text"] == "two\n"


async def test_a_change_still_under_review_is_marked_again_when_the_lab_is_reopened(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    first.set_source("c03", "print three\n", "assistant")  # not kept or reverted yet
    await first.close()

    second = await open_lab(path)

    cell = second.notebook.get("c03")
    assert (cell.source, cell.review_baseline, cell.review_by) == ("print three", "print two", "assistant")


async def test_the_assistant_can_take_a_large_image_in_one_message(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)

    options = Assistant(await open_lab(path))._options()

    # A 1000x800 plot is about 3 MB in base64; the SDK's default of 1 MiB ended the conversation.
    assert options.max_buffer_size is not None and options.max_buffer_size >= 32 * 1024 * 1024


async def test_a_widget_view_is_not_restored(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    widget = {"application/vnd.jupyter.widget-view+json": {"model_id": "w1"}}
    outputs = [
        {"output_type": "display_data", "data": dict(widget), "metadata": {}},
        {
            "output_type": "display_data",
            "data": {**widget, "text/plain": "IntSlider(value=3)"},
            "metadata": {},
        },
    ]
    LabFiles(path).write_state("outputs", [{"source": "print one", "outputs": outputs}])

    session = await open_lab(path)

    assert [output["data"] for output in session.notebook.get("c02").outputs] == [
        {"text/plain": "IntSlider(value=3)"}
    ]


async def test_outputs_find_their_cells_after_cells_were_added_above(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    await first.run_cells(["c02", "c03"], "participant")
    first.insert_cell("print zero", "code", after="", actor="participant")
    await first.close()

    second = await open_lab(path)

    shown = {cell.source: cell.outputs for cell in second.notebook.cells if cell.outputs}
    assert {source: outputs[0]["text"] for source, outputs in shown.items()} == {
        "print one": "one\n",
        "print two": "two\n",
    }


@pytest.mark.parametrize("state", ["{not json", '{"a": 1}', "[1, 2]", '[{"source": "print one"}]'])
async def test_state_that_cannot_be_understood_is_ignored(tmp_path, state):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    files = LabFiles(path)
    files.write_state("outputs", [])
    (tmp_path / ".aisb-workspace" / "day1_workspace.py.outputs.json").write_text(state)
    (tmp_path / ".aisb-workspace" / "day1_workspace.py.chat.json").write_text(state)

    session = await open_lab(path)

    assert session.notebook.get("c02").outputs == []
    assert Assistant(session).snapshot()["chat"] == []


def test_the_state_folder_tells_git_to_ignore_it(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)

    LabFiles(path).write_state("outputs", [])

    assert (tmp_path / ".aisb-workspace" / ".gitignore").read_text() == "*\n"


async def test_the_earlier_chat_is_shown_with_a_notice_that_it_is_not_remembered(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    earlier = [{"id": "m1", "kind": "user", "text": "Why did this fail?", "cell": "c01"}]
    LabFiles(path).write_state("chat", earlier)

    assistant = Assistant(await open_lab(path))

    chat = assistant.snapshot()["chat"]
    assert [item["kind"] for item in chat] == ["user", "notice"]
    assert chat[1]["id"] == "m2"


async def test_a_conversation_claude_code_still_has_is_resumed(tmp_path, monkeypatch):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = Assistant(await open_lab(path))
    first._transcript.add(kind="user", text="Why did this fail?", cell="c01")
    first._relay.cost_so_far = 0.25
    first._remember_chat()
    assert first._options().resume is None, "a new conversation has nothing to resume"
    conversation = first._options().session_id
    monkeypatch.setattr(agent, "get_session_info", lambda id, directory: id == conversation or None)

    second = Assistant(await open_lab(path))

    options = second._options()
    assert (options.resume, options.session_id) == (conversation, None)
    assert [item["kind"] for item in second.snapshot()["chat"]] == ["user"], "nothing was forgotten"
    assert second._relay.cost_so_far == 0.25, "what the conversation cost before is not charged again"
    assert agent.REOPENED in second._with_context("Go on", None)
    assert second._with_context("Go on", None) == "Go on", "told once"

    await second.reset()
    assert second._options().resume is None


async def test_closing_the_assistant_stops_its_turn_first(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    assistant = Assistant(await open_lab(path))
    stopped = []

    class TurnInProgress:
        async def interrupt(self):
            stopped.append(True)

    # As in the middle of a turn: a lab switch closes the assistant now.
    assistant._client, assistant.running = TurnInProgress(), True  # type: ignore[assignment]

    await assistant.close()

    assert stopped == [True] and not assistant.running


async def test_progress_is_remembered_across_restarts(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    first = await open_lab(path)
    await first.run_cells(["c02", "c03"], "participant")
    await first.restart_kernel()
    assert first.notebook.get("c02").worked_source == "print one" and first.notebook.get("c02").has_run
    await first.settle()  # what was remembered so far does not know of the edit
    first.set_source("c03", "print changed", "participant")
    await first.close()

    second = await open_lab(path)

    unchanged, edited = second.notebook.get("c02"), second.notebook.get("c03")
    assert unchanged.has_run and unchanged.worked_source == "print one"
    assert edited.has_run and edited.worked_source is None


async def test_code_that_worked_and_then_fails_no_longer_counts(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    session = await open_lab(path)
    await session.run_cells(["c02"], "participant")
    session.set_source("c02", "fail", "participant")
    await session.run_cells(["c02"], "participant")
    cell = session.notebook.get("c02")
    assert cell.worked_source == "print one"  # an undo brings back code that worked

    cell.worked_source = "fail"  # it worked before, with other code above it, say
    await session.run_cells(["c02"], "participant")
    assert cell.worked_source is None
    await session.close()
