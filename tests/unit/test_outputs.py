from aisb_workspace.core import outputs


def message(msg_type, **content):
    return {"msg_type": msg_type, "content": content}


def stream(text, name="stdout"):
    return message("stream", name=name, text=text)


def test_consecutive_writes_to_one_stream_merge():
    cell_outputs = []

    first = outputs.fold(cell_outputs, stream("a"))
    second = outputs.fold(cell_outputs, stream("b"))
    outputs.fold(cell_outputs, stream("oops", name="stderr"))

    assert [o["text"] for o in cell_outputs] == ["ab", "oops"]
    assert first[0]["kind"] == "append"
    assert second == [{"kind": "append_text", "index": 0, "text": "b"}]


def test_reported_changes_are_not_affected_by_later_output():
    cell_outputs = []

    first = outputs.fold(cell_outputs, stream("a"))
    outputs.fold(cell_outputs, stream("b"))

    assert first[0]["output"]["text"] == "a"


def test_carriage_return_overwrites_the_line_like_a_progress_bar():
    cell_outputs = []

    outputs.fold(cell_outputs, stream("header\n 10%"))
    change = outputs.fold(cell_outputs, stream("\r 50%"))
    outputs.fold(cell_outputs, stream("\r100%\ndone\n"))

    assert cell_outputs[0]["text"] == "header\n100%\ndone\n"
    assert change[0]["kind"] == "replace"


def test_runaway_output_is_cut_in_the_middle(monkeypatch):
    monkeypatch.setattr(outputs, "MAX_STREAM_CHARS", 100)
    cell_outputs = []

    outputs.fold(cell_outputs, stream("start "))
    outputs.fold(cell_outputs, stream("x" * 500 + " end"))

    text = cell_outputs[0]["text"]
    assert text.startswith("start ") and text.endswith(" end")
    assert "truncated" in text and len(text) < 300


def test_rich_results_errors_and_clear():
    cell_outputs = []

    outputs.fold(cell_outputs, message("display_data", data={"text/html": "<b>x</b>"}, metadata={}))
    outputs.fold(cell_outputs, message("execute_result", data={"text/plain": "3"}, execution_count=2))
    outputs.fold(cell_outputs, message("error", ename="E", evalue="bad", traceback=["tb"]))
    assert [o["output_type"] for o in cell_outputs] == ["display_data", "execute_result", "error"]

    assert outputs.fold(cell_outputs, message("clear_output", wait=False)) == [{"kind": "clear"}]
    assert cell_outputs == []


def test_update_display_replaces_outputs_with_the_same_id():
    cell_outputs = []
    outputs.fold(
        cell_outputs, message("display_data", data={"text/plain": "0%"}, transient={"display_id": "bar"})
    )
    outputs.fold(cell_outputs, stream("unrelated"))

    update = message("update_display_data", data={"text/plain": "80%"}, transient={"display_id": "bar"})
    changes = outputs.update_display(cell_outputs, update)

    assert cell_outputs[0]["data"] == {"text/plain": "80%"}
    assert [(c["kind"], c["index"]) for c in changes] == [("replace", 0)]


def test_as_text_strips_colour_and_summarises_images():
    cell_outputs = [
        {"output_type": "stream", "name": "stdout", "text": "hello\n"},
        {"output_type": "display_data", "data": {"image/png": "AAAA", "text/plain": "<Figure>"}},
        {"output_type": "error", "ename": "E", "evalue": "bad", "traceback": ["\x1b[31mE\x1b[0m: bad"]},
    ]

    assert outputs.as_text(cell_outputs) == "hello\n[image/png output]\nE: bad"
    assert outputs.images(cell_outputs) == [{"data": "AAAA", "mime_type": "image/png"}]


def test_as_text_cuts_long_output_in_the_middle():
    text = outputs.as_text(
        [{"output_type": "stream", "name": "stdout", "text": "a" * 50 + "b" * 50}], limit=20
    )

    assert text.startswith("a" * 10) and text.endswith("b" * 10) and "left out" in text


def test_folder_defers_a_waiting_clear_until_the_next_output():
    folder = outputs.Folder([])
    folder.apply(stream("frame 1"))

    assert folder.apply(message("clear_output", wait=True)) == []
    assert folder.outputs[0]["text"] == "frame 1"  # still shown, so nothing flickers

    changes = folder.apply(stream("frame 2"))
    assert [change["kind"] for change in changes] == ["clear", "append"]
    assert [o["text"] for o in folder.outputs] == ["frame 2"]


def test_a_huge_first_chunk_of_output_is_cut_too(monkeypatch):
    monkeypatch.setattr(outputs, "MAX_STREAM_CHARS", 100)
    stored: list = []

    outputs.fold(stored, stream("x" * 1000))

    assert len(stored[0]["text"]) < 200 and "output truncated" in stored[0]["text"]
