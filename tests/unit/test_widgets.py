import base64

from aisb_workspace.core.widgets import WidgetRelay

from .fakes import FakeKernel


def comm(msg_type, comm_id, state=None, buffers=()):
    data = {"method": "update", "state": state} if state is not None else {}
    return {"msg_type": msg_type, "content": {"comm_id": comm_id, "data": data}, "buffers": list(buffers)}


def output(text, request):
    return {
        "msg_type": "stream",
        "content": {"name": "stdout", "text": text},
        "parent_header": {"msg_id": request},
    }


def make_relay():
    kernel, events = FakeKernel(), []
    return WidgetRelay(kernel, events.append), kernel, events


def test_kernel_comm_messages_reach_browsers_with_binary_data_as_base64():
    relay, kernel, events = make_relay()

    kernel.on_comm(comm("comm_open", "w1", state={"value": 3}, buffers=[b"\x00\x01"]))

    assert events[0]["type"] == "comm"
    assert events[0]["msg_type"] == "comm_open"
    assert events[0]["content"]["data"]["state"] == {"value": 3}
    assert events[0]["buffers"] == [base64.b64encode(b"\x00\x01").decode()]


def test_browser_comm_messages_reach_the_kernel():
    relay, kernel, _ = make_relay()

    relay.from_browser("comm_msg", {"comm_id": "w1", "data": {"method": "update", "state": {"value": 7}}}, [])

    assert kernel.comms_sent == [
        ("comm_msg", {"comm_id": "w1", "data": {"method": "update", "state": {"value": 7}}})
    ]


def test_an_output_widget_captures_the_output_of_the_request_it_names():
    relay, kernel, events = make_relay()
    kernel.on_comm(comm("comm_open", "out", state={"outputs": [], "msg_id": ""}))
    kernel.on_comm(comm("comm_msg", "out", state={"msg_id": "req1"}))
    events.clear()

    assert relay.capture(output("captured\n", "req1")) is True
    assert relay.capture(output("not captured\n", "req2")) is False

    shown = [{"output_type": "stream", "name": "stdout", "text": "captured\n"}]
    assert events[-1]["content"]["data"]["state"] == {"outputs": shown}
    # The kernel's copy of the widget is told as well, as a browser would do.
    assert kernel.comms_sent[-1][1]["data"]["state"] == {"outputs": shown}


def test_capturing_stops_when_the_widget_says_so_or_closes():
    relay, kernel, _ = make_relay()
    kernel.on_comm(comm("comm_open", "out", state={"outputs": [], "msg_id": "req1"}))

    kernel.on_comm(comm("comm_msg", "out", state={"msg_id": ""}))
    assert relay.capture(output("later\n", "req1")) is False

    kernel.on_comm(comm("comm_msg", "out", state={"msg_id": "req2"}))
    kernel.on_comm(comm("comm_close", "out"))
    assert relay.capture(output("closed\n", "req2")) is False


def test_restart_forgets_widgets():
    relay, kernel, _ = make_relay()
    kernel.on_comm(comm("comm_open", "out", state={"outputs": [], "msg_id": "req1"}))

    relay.reset()

    assert relay.capture(output("x", "req1")) is False
