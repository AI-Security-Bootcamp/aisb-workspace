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

# Shell commands that change something on another machine: a pattern for the start
# of the command, the reason shown to the assistant, and whether the command is
# fine when it only talks to this machine.
_REMOTE_ACTIONS: list[tuple[re.Pattern[str], str, bool]] = [
    (re.compile(r"git(?:\s+(?:-[cC]\s+\S+|-\S+))*\s+push\b"), "pushes commits to a remote repository", False),
    (re.compile(r"(?:ssh|scp|sftp)\s"), "opens a session on another machine", False),
    (re.compile(r"rsync\s.*\s\S+:\S*"), "copies files to another machine", False),
    (
        re.compile(
            r"curl\s(?:.*\s)?(?:-[A-Za-z]*X\s*(?!GET\b|HEAD\b)\w+|--request[ =](?!GET\b|HEAD\b)\w+"
            r"|(?<=\s)-[A-Za-z]*[dFT](?:\s|$)|--data\S*|--form\S*|--upload-file|--json)"
        ),
        "sends data to a remote server",
        True,
    ),
    (re.compile(r"wget\s.*--(?:post-data|post-file|method)"), "sends data to a remote server", True),
    (
        re.compile(
            r"gh\s+(?:pr|issue|release|repo|gist|workflow|secret|variable)\s+"
            r"(?!list\b|view\b|status\b|diff\b|checks\b|clone\b)\w+"
        ),
        "changes something on GitHub",
        False,
    ),
    (
        re.compile(r"gh\s+api\s.*(?:-X\s*(?!GET)\w+|--method[ =](?!GET)\w+|\s-[fF]\s)"),
        "changes something on GitHub",
        False,
    ),
    (re.compile(r"(?:docker|podman)\s+push\b"), "publishes an image", False),
    (re.compile(r"(?:npm|yarn|pnpm)\s+publish\b|twine\s+upload\b"), "publishes a package", False),
    (re.compile(r"(?:hf|huggingface-cli)\s+upload\b"), "uploads to the Hugging Face Hub", False),
]

# What separates one command from the next on a shell line.
_COMMAND_SEPARATORS = re.compile(r"\|\||&&|[;|&\n]")
# What may stand before the command's name: an opening parenthesis, `sudo`, `VAR=value`.
_COMMAND_PREFIX = re.compile(r"^(?:\(\s*|sudo\s+|\w+=\S*\s+)+")
_URL_HOST = re.compile(r"https?://([^/\s:\'\"]+)")
_THIS_MACHINE = {"localhost", "127.0.0.1", "0.0.0.0", "[::1]"}


def refusal_for_command(command: str) -> str | None:
    """Why a shell command is refused, or None if it may run."""
    for part in _COMMAND_SEPARATORS.split(command):
        part = _COMMAND_PREFIX.sub("", part.strip())
        for pattern, effect, fine_locally in _REMOTE_ACTIONS:
            if pattern.match(part) and not (fine_locally and _only_this_machine(part)):
                return (
                    f"Refused: this command {effect}. Work here stays on the participant's machine, and "
                    "the internet is read-only for you. If the participant wants this done, tell them the "
                    "command so they can run it themselves."
                )
    return None


def _only_this_machine(command: str) -> bool:
    """Whether every URL in the command points at this machine (a local model server, a lab target)."""
    hosts = _URL_HOST.findall(command)
    return bool(hosts) and all(host in _THIS_MACHINE for host in hosts)


def refusal_for_file_edit(target: Path, lab_path: Path) -> str | None:
    """Why editing a file is refused, or None if it may be edited."""
    if target.resolve() == lab_path.resolve():
        return (
            "Refused: this is the open lab. Change it with the notebook tools (edit_cell, replace_in_cell, "
            "set_form_field, insert_cell), so the participant sees each change and can undo it."
        )
    return None
