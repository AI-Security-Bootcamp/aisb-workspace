"""What the assistant may do outside the notebook.

The assistant can do what a participant can do on their own machine: read and
edit files, run commands, read the web. Two things are refused:

- changing the lab file behind Workspace's back (edits to it go through the
  notebook tools, where the participant sees them and can undo them);
- commands that act on other systems. All work is an exercise confined to the
  participant's machine, and the internet is read-only for the assistant.

The command check is a guard against mistakes, not a sandbox: code run in the
notebook's kernel can still reach the network. The assistant's instructions
carry the actual rule (see prompt.py).
"""

import re
from pathlib import Path

# Shell commands that change something on another machine. Each entry is a
# pattern and the reason shown to the assistant.
_REMOTE_ACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bgit\b[^;&|\n]*?\spush\b"), "pushes commits to a remote repository"),
    (re.compile(r"\b(?:ssh|scp|sftp)\s"), "opens a session on another machine"),
    (re.compile(r"\brsync\s.*\s\S+:\S*"), "copies files to another machine"),
    (
        re.compile(
            r"\bcurl\s(?:.*\s)?(?:-X\s*(?!GET\b|HEAD\b)\w+|--request[ =](?!GET\b|HEAD\b)\w+"
            r"|-d\b|--data\S*|-F\b|--form\S*|-T\b|--upload-file|--json)"
        ),
        "sends data to a remote server",
    ),
    (re.compile(r"\bwget\s.*--(?:post-data|post-file|method)"), "sends data to a remote server"),
    (
        re.compile(
            r"\bgh\s+(?:pr|issue|release|repo|gist|workflow|secret|variable)\s+(?!list|view|status|diff|checks)\w+"
        ),
        "changes something on GitHub",
    ),
    (
        re.compile(r"\bgh\s+api\s.*(?:-X\s*(?!GET)\w+|--method[ =](?!GET)\w+|\s-[fF]\s)"),
        "changes something on GitHub",
    ),
    (re.compile(r"\b(?:docker|podman)\s+push\b"), "publishes an image"),
    (re.compile(r"\b(?:npm|yarn|pnpm)\s+publish\b|\btwine\s+upload\b"), "publishes a package"),
]


def refusal_for_command(command: str) -> str | None:
    """Why a shell command is refused, or None if it may run."""
    for pattern, effect in _REMOTE_ACTIONS:
        if pattern.search(command):
            return (
                f"Refused: this command {effect}. Work here stays on the participant's machine, and the "
                "internet is read-only for you. If the participant wants this done, tell them the command "
                "so they can run it themselves."
            )
    return None


def refusal_for_file_edit(target: Path, lab_path: Path) -> str | None:
    """Why editing a file is refused, or None if it may be edited."""
    if target.resolve() == lab_path.resolve():
        return (
            "Refused: this is the open lab. Change it with the notebook tools (edit_cell, replace_in_cell, "
            "set_form_field, insert_cell), so the participant sees each change and can undo it."
        )
    return None
