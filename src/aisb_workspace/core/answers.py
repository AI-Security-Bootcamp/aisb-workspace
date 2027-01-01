"""The labs as handed out, and the files participants work in.

A lab is handed out as `section2_workspace.py`, and an update (`git pull`) may replace it at any
time. So participants never work in it: opening it opens their copy next to it,
`section2_answers.py`, made the first time. The copy's header names the lab it was made from and
that lab's version, git's own ID for the file's content, so that git can still give that version
back after the lab was updated. The header is committed with the answers and so also serves a
partner who continues on another machine.
"""

from pathlib import Path

from ..labfile import LabFileError, LabSettings, copied, parse_lab
from .git import git

LAB_SUFFIX = "_workspace.py"
ANSWERS_SUFFIX = "_answers.py"


class NotWorkspaceAnswers(Exception):
    """A file has the name of an answers file but Workspace did not make it; the message says so."""

    def __init__(self, path: Path):
        super().__init__(
            f"{path.name} exists already, but Workspace did not make it, so it is left alone. "
            "To do this lab in Workspace, rename that file first."
        )


def is_handed_out(path: Path) -> bool:
    return path.name.endswith(LAB_SUFFIX)


def answers_path(lab: Path, owner: str = "") -> Path:
    """Where the work on a handed-out lab goes; with `owner`, the work on that person's own copy."""
    stem = lab.name.removesuffix(LAB_SUFFIX)
    return lab.with_name(f"{stem}_{owner}{ANSWERS_SUFFIX}" if owner else f"{stem}{ANSWERS_SUFFIX}")


def work_file(path: Path, authoring: bool = False) -> Path:
    """The file that opening `path` opens: for a handed-out lab its answers file, which may not exist yet.

    Content authors open the handed-out lab itself.
    """
    return answers_path(path) if is_handed_out(path) and not authoring else path


def prepare_work_file(path: Path, authoring: bool = False) -> Path:
    """`work_file`, made from the handed-out lab if it does not exist yet.

    Raises NotWorkspaceAnswers if a file is there that Workspace did not make, and LabFileError
    if the handed-out lab is not a valid lab.
    """
    target = work_file(path, authoring)
    if target != path and not target.exists():
        text = path.read_text(encoding="utf-8")
        parse_lab(text)
        target.write_text(copied(text, path.name, version_of(path)), encoding="utf-8")
    elif target.name.endswith(ANSWERS_SUFFIX) and not made_by_workspace(target):
        raise NotWorkspaceAnswers(target)
    return target


def made_by_workspace(answers: Path) -> bool:
    # Only its own header is asked for: a file that became invalid since is still Workspace's.
    return (
        "\n#   copied_from:" in answers.read_text(encoding="utf-8", errors="replace").split("\n# ---", 1)[0]
    )


def handed_out_lab(answers: Path, settings: LabSettings) -> Path | None:
    """The handed-out lab an answers file was made from; None if it is not such a copy."""
    return answers.with_name(settings.copied_from) if settings.copied_from else None


def version_of(lab: Path) -> str:
    """git's ID for the content of a handed-out lab; "" if git cannot be asked."""
    return (git(lab.parent, "hash-object", "--", lab.name) or "").strip()


def settings_of(path: Path) -> LabSettings | None:
    """The header settings of a lab or answers file; None if it cannot be read as a lab."""
    try:
        return parse_lab(path.read_text(encoding="utf-8")).settings
    except (OSError, UnicodeDecodeError, LabFileError):
        return None
