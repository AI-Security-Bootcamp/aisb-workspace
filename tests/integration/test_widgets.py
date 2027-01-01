"""ipywidgets against a real kernel: the relay must make them work without a Jupyter frontend."""

import asyncio
import sys

import pytest

from aisb_workspace.core.files import LabFiles
from aisb_workspace.core.kernel import JupyterKernel
from aisb_workspace.core.session import Delays, LabSession

LAB = """\
# %%
import ipywidgets as widgets
slider = widgets.IntSlider(value=3, description="n")
slider

# %%
print(slider.value)

# %%
out = widgets.Output()
with out:
    print("inside the widget")
print("in the cell")

# %%
from ipywidgets import interact
interact(lambda n: print("n is", n), n=slider);
"""


@pytest.fixture
async def lab(tmp_path):
    path = tmp_path / "day1_workspace.py"
    path.write_text(LAB)
    files = LabFiles(path)
    session = LabSession.open(
        files, JupyterKernel(sys.executable, cwd=files.folder), delays=Delays(save=0, lint=0, output=0)
    )
    comms = []
    session.subscribe(lambda event: comms.append(event) if event["type"] == "comm" else None)
    await session.start()
    yield session, comms
    await session.close()


def text_of(cell):
    return "".join(output.get("text", "") for output in cell.outputs)


async def until(condition):
    async with asyncio.timeout(20):
        while not condition():
            await asyncio.sleep(0.02)


async def test_a_widget_is_announced_and_follows_the_browser(lab):
    session, comms = lab
    assert await session.run_cells(["c01"], "participant")

    opened = [e for e in comms if e["msg_type"] == "comm_open"]
    slider = next(e for e in opened if e["content"]["data"]["state"].get("description") == "n")
    view = session.notebook.get("c01").outputs[0]["data"]["application/vnd.jupyter.widget-view+json"]
    assert view["model_id"] == slider["content"]["comm_id"]

    # The participant drags the slider in the browser.
    update = {
        "comm_id": view["model_id"],
        "data": {"method": "update", "state": {"value": 8}, "buffer_paths": []},
    }
    session.widgets.from_browser("comm_msg", update, [])
    await session.run_cells(["c02"], "participant")

    assert text_of(session.notebook.get("c02")) == "8\n"

    # A browser that connects now is told about the slider, with the value it has by now.
    def known_value():
        states = {
            e["content"]["comm_id"]: e["content"]["data"]["state"] for e in session.widgets.open_widgets()
        }
        return states.get(view["model_id"], {}).get("value")

    await until(lambda: known_value() == 8)


async def test_output_widget_keeps_what_is_printed_inside_it(lab):
    session, comms = lab
    await session.run_cells(["c01", "c03"], "participant")

    assert text_of(session.notebook.get("c03")) == "in the cell\n"
    updates = [e["content"]["data"]["state"] for e in comms if e["content"]["data"].get("method") == "update"]
    captured = [state["outputs"] for state in updates if state.get("outputs")]
    assert captured[-1][0]["text"] == "inside the widget\n"


async def test_interact_reruns_when_the_browser_changes_the_widget(lab):
    session, comms = lab
    await session.run_cells(["c01", "c04"], "participant")
    slider_id = session.notebook.get("c01").outputs[0]["data"]["application/vnd.jupyter.widget-view+json"][
        "model_id"
    ]

    def shown_texts():
        states = [e["content"]["data"].get("state", {}) for e in comms if e["msg_type"] == "comm_msg"]
        return [o.get("text") for state in states for o in state.get("outputs", [])]

    await until(lambda: "n is 3\n" in shown_texts())

    # No cell is running now: the output of the callback is "stray" and must still be captured.
    update = {"comm_id": slider_id, "data": {"method": "update", "state": {"value": 5}, "buffer_paths": []}}
    session.widgets.from_browser("comm_msg", update, [])

    await until(lambda: "n is 5\n" in shown_texts())
