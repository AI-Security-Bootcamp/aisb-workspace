import base64

from aisb_workspace.core.widgets import WidgetRelay

from .fakes import FakeKernel


def comm(msg_type, comm_id, state=None, buffers=(), buffer_paths=(), method="update"):
    data = {"method": method, "state": state, "buffer_paths": list(buffer_paths)} if state is not None else {}
    content = {"comm_id": comm_id, "target_name": "jupyter.widget", "data": data}
    return {
        "msg_type": msg_type,
        "content": content,
        "metadata": {"version": "2.1.0"},
        "buffers": list(buffers),
    }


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

    kernel.on_comm(
        comm("comm_open", "w1", state={"value": 3}, buffers=[b"\x00\x01"], buffer_paths=[["image"]])
    )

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


def test_a_browser_that_connects_late_gets_each_widget_in_its_current_state():
    relay, kernel, _ = make_relay()
    kernel.on_comm(comm("comm_open", "slider", state={"value": 3, "max": 10}))
    kernel.on_comm(comm("comm_msg", "slider", state={"value": 8}))
    kernel.on_comm(
        comm("comm_open", "image", state={"format": "png"}, buffers=[b"old"], buffer_paths=[["value"]])
    )
    kernel.on_comm(
        comm("comm_msg", "image", state={}, buffers=[b"new"], buffer_paths=[["value"]], method="echo_update")
    )
    kernel.on_comm(comm("comm_open", "gone", state={}))
    kernel.on_comm(comm("comm_close", "gone"))

    slider, image = relay.open_widgets()

    assert (slider["msg_type"], slider["metadata"]) == ("comm_open", {"version": "2.1.0"})
    assert slider["content"]["comm_id"] == "slider"
    assert slider["content"]["data"]["state"] == {"value": 8, "max": 10}
    assert image["content"]["data"]["buffer_paths"] == [["value"]]
    assert image["buffers"] == [base64.b64encode(b"new").decode()]


def test_a_value_set_again_without_binary_data_drops_the_old_binary_data():
    relay, kernel, _ = make_relay()
    kernel.on_comm(comm("comm_open", "image", state={}, buffers=[b"bytes"], buffer_paths=[["value"]]))
    kernel.on_comm(comm("comm_msg", "image", state={"value": None}))

    (image,) = relay.open_widgets()

    assert image["buffers"] == [] and image["content"]["data"]["state"] == {"value": None}


def test_an_output_widget_captures_the_output_of_the_request_it_names():
    relay, kernel, events = make_relay()
    kernel.on_comm(comm("comm_open", "out", state={"outputs": [], "msg_id": ""}))
    kernel.on_comm(comm("comm_msg", "out", state={"msg_id": "req1"}))
    events.clear()

    assert relay.capture(output("captured\n", "req1")) is True
    assert relay.capture(output("not captured\n", "req2")) is False

    shown = [{"output_type": "stream", "name": "stdout", "text": "captured\n"}]
    assert events[-1]["content"]["data"]["state"] == {"outputs": shown}
    # A browser that connects now sees the captured output as well.
    assert relay.open_widgets()[0]["content"]["data"]["state"]["outputs"] == shown


def test_the_kernel_learns_the_captured_output_once_when_capturing_ends():
    relay, kernel, _ = make_relay()
    kernel.on_comm(comm("comm_open", "out", state={"outputs": [], "msg_id": "req1"}))
    relay.capture(output("a\n", "req1"))
    relay.capture(output("b\n", "req1"))
    assert kernel.comms_sent == []  # not per message: the kernel would echo every state back

    kernel.on_comm(comm("comm_msg", "out", state={"msg_id": ""}))

    assert [content["data"]["state"]["outputs"][0]["text"] for _, content in kernel.comms_sent] == ["a\nb\n"]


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
    assert relay.open_widgets() == []
