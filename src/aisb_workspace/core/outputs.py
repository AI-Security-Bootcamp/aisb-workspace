"""Cell outputs: folding the kernel's messages into what a cell shows.

Outputs are stored as in the Jupyter notebook format (nbformat): a list of
`stream`, `display_data`, `execute_result` and `error` entries. `fold` applies
one kernel message to such a list and reports what changed, so that the
interface can update just that part instead of redrawing every output.
"""

import re
from typing import Any

from .kernel import Message

Output = dict[str, Any]
# One change to a cell's output list:
#   {"kind": "append", "output": {...}}
#   {"kind": "append_text", "index": 3, "text": "more"}   (more text for a stream output)
#   {"kind": "replace", "index": 3, "output": {...}}
#   {"kind": "clear"}
Change = dict[str, Any]

# A stream output longer than this is cut in the middle: a runaway print loop
# must not take the browser down with it.
MAX_STREAM_CHARS = 400_000
_TRUNCATION_NOTE = "\n\n... [output truncated: {dropped} characters left out] ...\n\n"

_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def fold(outputs: list[Output], message: Message) -> list[Change]:
    """Apply one kernel message to `outputs` (in place) and return the changes made."""
    kind, content = message["msg_type"], message["content"]

    if kind == "stream":
        return [_fold_stream(outputs, content["name"], content["text"])]
    if kind in ("display_data", "execute_result"):
        output: Output = {
            "output_type": kind,
            "data": content["data"],
            "metadata": content.get("metadata", {}),
        }
        if kind == "execute_result":
            output["execution_count"] = content.get("execution_count")
        # Remembered so a later update_display_data can find this output.
        display_id = content.get("transient", {}).get("display_id")
        if display_id:
            output["display_id"] = display_id
        return [_append(outputs, output)]
    if kind == "error":
        error = {key: content[key] for key in ("ename", "evalue", "traceback")}
        return [_append(outputs, {"output_type": "error", **error})]
    if kind == "clear_output":
        outputs.clear()
        return [{"kind": "clear"}]
    return []


class Folder:
    """Folds a stream of kernel messages into one output list.

    Unlike `fold`, it honours `clear_output(wait=True)`: the old outputs stay
    until the next one arrives, so a redrawn plot or progress display does not
    flicker.
    """

    def __init__(self, outputs: list[Output]):
        self.outputs = outputs
        self._clear_pending = False

    def apply(self, message: Message) -> list[Change]:
        if message["msg_type"] == "clear_output" and message["content"].get("wait"):
            self._clear_pending = True
            return []
        changes = fold(self.outputs, message)
        if changes and self._clear_pending:
            self._clear_pending = False
            if changes[0]["kind"] != "clear":
                # Redo the fold on an empty list: the deferred clear happens first.
                self.outputs.clear()
                changes = [{"kind": "clear"}, *fold(self.outputs, message)]
        return changes


def update_display(outputs: list[Output], message: Message) -> list[Change]:
    """Apply an `update_display_data` message: replace the outputs that share its display id."""
    content = message["content"]
    display_id = content.get("transient", {}).get("display_id")
    changes = []
    for index, output in enumerate(outputs):
        if display_id and output.get("display_id") == display_id:
            output["data"], output["metadata"] = content["data"], content.get("metadata", {})
            changes.append({"kind": "replace", "index": index, "output": dict(output)})
    return changes


def _append(outputs: list[Output], output: Output) -> Change:
    outputs.append(output)
    # A copy: the stored output may grow before this change is sent.
    return {"kind": "append", "output": dict(output)}


def _fold_stream(outputs: list[Output], name: str, text: str) -> Change:
    """Add text to stdout/stderr, merging consecutive writes to the same stream into one output."""
    last = outputs[-1] if outputs else None
    if not (last and last["output_type"] == "stream" and last["name"] == name):
        return _append(
            outputs,
            {"output_type": "stream", "name": name, "text": _truncate_middle(_apply_carriage_returns(text))},
        )

    index = len(outputs) - 1
    combined = last["text"] + text
    rewrites_text = "\r" in text or "\b" in text or len(combined) > MAX_STREAM_CHARS
    if not rewrites_text:
        last["text"] = combined
        return {"kind": "append_text", "index": index, "text": text}
    last["text"] = _truncate_middle(_apply_carriage_returns(combined))
    return {"kind": "replace", "index": index, "output": dict(last)}


def _apply_carriage_returns(text: str) -> str:
    """Resolve `\\r` and `\\b` roughly as a terminal would, so progress bars overwrite themselves."""
    if "\r" not in text and "\b" not in text:
        return text
    # A backspace erases the character before it.
    while (erased := re.sub(r"[^\n\x08]\x08", "", text)) != text:
        text = erased
    text = text.replace("\b", "").replace("\r\n", "\n")
    return "\n".join(_resolve_line(line) for line in text.split("\n"))


def _resolve_line(line: str) -> str:
    """Text after a carriage return overwrites what was on the line before it."""
    if "\r" not in line:
        return line
    segments = [segment for segment in line.split("\r") if segment]
    shown = segments[-1] if segments else ""
    # A trailing return is kept, so that the next write still overwrites this line.
    return shown + ("\r" if line.endswith("\r") else "")


def _truncate_middle(text: str) -> str:
    if len(text) <= MAX_STREAM_CHARS:
        return text
    head, tail = MAX_STREAM_CHARS // 4, MAX_STREAM_CHARS // 2
    return text[:head] + _TRUNCATION_NOTE.format(dropped=len(text) - head - tail) + text[-tail:]


# ---- outputs as the assistant reads them ----------------------------------------


def as_text(outputs: list[Output], limit: int = 6000) -> str:
    """Outputs as plain text, cut in the middle if longer than `limit` characters."""
    parts = []
    for output in outputs:
        kind = output["output_type"]
        if kind == "stream":
            parts.append(output["text"])
        elif kind == "error":
            parts.append("\n".join(output["traceback"]))
        else:
            data = output["data"]
            image = next((mime for mime in data if mime.startswith("image/")), None)
            if image:
                parts.append(f"[{image} output]")
            elif "text/plain" in data:
                parts.append(data["text/plain"])
            else:
                parts.append(f"[{next(iter(data), 'empty')} output]")
    text = _ANSI_ESCAPE.sub("", "\n".join(part.rstrip("\n") for part in parts))
    if len(text) > limit:
        half = limit // 2
        text = f"{text[:half]}\n... [{len(text) - limit} characters left out] ...\n{text[-half:]}"
    return text


def images(outputs: list[Output], limit: int = 2) -> list[dict[str, str]]:
    """PNG and JPEG outputs, base64-encoded, so the assistant can look at plots."""
    found: list[dict[str, str]] = []
    for output in outputs:
        for mime in ("image/png", "image/jpeg"):
            data = output.get("data", {}).get(mime)
            if data and len(found) < limit:
                found.append({"data": data, "mime_type": mime})
    return found
