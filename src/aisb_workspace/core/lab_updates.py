"""Noticing that the handed-out lab was updated after the participant's copy of it was made.

The copy's header holds the version it was made from, and the handed-out lab is a file next to it
that `git pull` replaces (see answers.py). When the two no longer match, the participant is told,
and decides: have the assistant merge the update, look at the changes, or leave it. Nothing in
their copy changes by itself. Merged means that the header names the new version.
"""

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..labfile import LabFileError, LabSettings, parse_lab
from .answers import LAB_SUFFIX, handed_out_lab, version_of
from .files import LabFiles
from .git import git

_DISMISSED = "dismissed-update"


@dataclass(frozen=True)
class LabUpdate:
    """A version of the handed-out lab that the participant's copy does not have yet."""

    version: str
    # Tests or helper files changed since Python loaded them: it has to be restarted to use them.
    restart: bool

    def to_json(self) -> dict[str, Any]:
        return {"version": self.version, "restart": self.restart}


class LabUpdates:
    def __init__(self, files: LabFiles):
        self._files = files
        # When Python last started, by the clock that file times use.
        self._python_started = time.time()

    def python_started(self) -> None:
        self._python_started = time.time()

    def handed_out(self, settings: LabSettings) -> Path | None:
        return handed_out_lab(self._files.lab_path, settings)

    def pending(self, settings: LabSettings) -> LabUpdate | None:
        """The update to tell the participant about; None if there is none, or they chose "Not now"."""
        lab = self.handed_out(settings)
        if lab is None or not settings.copied_version or not lab.is_file():
            return None
        version = version_of(lab)
        if version in ("", settings.copied_version, self._files.read_state(_DISMISSED)):
            return None
        before, after = self.texts(settings)
        if before is not None and _cells(before) == _cells(after):
            return None  # only the header changed, such as the comments that say what the file is
        return LabUpdate(version, restart=self._helpers_changed(lab, settings))

    def dismiss(self, version: str) -> None:
        """Say nothing about this version again, on this machine; the next one is told about."""
        self._files.write_state(_DISMISSED, version)

    def texts(self, settings: LabSettings) -> tuple[str | None, str]:
        """The handed-out lab as it was when the copy was made, and as it is now.

        The first is None if git does not have that version: the clone has no full history, or
        the version was never committed.
        """
        lab = self.handed_out(settings)
        assert lab is not None, "only asked about a copy"
        before = git(self._files.root, "cat-file", "blob", settings.copied_version or "")
        return before, lab.read_text(encoding="utf-8")

    def _helpers_changed(self, lab: Path, settings: LabSettings) -> bool:
        tests = lab.with_name(lab.name.removesuffix(LAB_SUFFIX) + "_test.py")
        helpers = {tests, *(self._files.resolve(path) for path in settings.files)}
        return any(path.is_file() and path.stat().st_mtime > self._python_started for path in helpers)


def _cells(text: str) -> object:
    try:
        return parse_lab(text).cells
    except LabFileError:
        return text
