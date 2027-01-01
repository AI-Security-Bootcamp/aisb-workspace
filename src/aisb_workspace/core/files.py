"""Where a lab lives on disk, and the files around it."""

import json
import logging
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from ..labfile import LabFileError, LabSettings, parse_lab
from ..labfile.solutions import solution_definitions
from .answers import handed_out_lab

log = logging.getLogger(__name__)

# Folder next to the lab file for what Workspace remembers between runs. Not for git.
STATE_FOLDER = ".aisb-workspace"
# Files larger than this are not shown in the file viewer.
MAX_VIEWABLE_BYTES = 2_000_000


class FileAccessError(OSError):
    """A file the participant asked for cannot be shown; the message says why."""


class LabChangedOutside(OSError):
    """The lab file is not as Workspace left it: another program has written to it."""


def repository_root(start: Path) -> Path:
    """The repository `start` is in: the nearest folder that holds `.git`, or `start` itself outside one."""
    start = start.resolve()
    return next((folder for folder in (start, *start.parents) if (folder / ".git").exists()), start)


class LabFiles:
    """Paths and file access for one lab file."""

    def __init__(self, lab_path: Path):
        self.lab_path = lab_path.resolve()
        self.folder = self.lab_path.parent
        self.root = repository_root(self.folder)
        # The lab file as Workspace last read or wrote it, to notice writes by anyone else.
        self._lab_seen: tuple[int, int] | None = None
        # Its content then: a file rewritten with the same content (git stash and pop) is still ours.
        self._lab_text: str | None = None
        self._solutions_cache: tuple[Path, int, dict[str, str]] | None = None
        self._originals_cache: tuple[Path, int, dict[str, str]] | None = None
        # The stamp taken by the last `peek_lab`.
        self._peeked: tuple[int, int] | None = None

    # ---- the lab file itself ----

    def read_lab(self) -> str:
        text = self.lab_path.read_text(encoding="utf-8")
        self._lab_seen, self._lab_text = self._lab_stamp(), text
        return text

    @property
    def known_text(self) -> str:
        """The lab file as Workspace last read or wrote it: the base when another program changed it."""
        assert self._lab_text is not None, "read_lab() comes first"
        return self._lab_text

    def peek_lab(self) -> str:
        """The lab file as it is now, without taking it as known (see `adopt`). OSError if it is gone."""
        # The stamp is taken before reading: a write landing after the read then still shows as
        # a change when saving, instead of being taken as known and overwritten.
        self._peeked = self._lab_stamp()
        return self.lab_path.read_text(encoding="utf-8")

    def adopt(self, text: str) -> None:
        """Take `text`, just read with `peek_lab`, as the file's known content: saving over it is fine now."""
        self._lab_seen, self._lab_text = self._peeked, text

    def write_lab(self, text: str) -> None:
        """Save the lab, unless another program wrote the file in the meantime (`LabChangedOutside`)."""
        if self._lab_seen is not None and self._lab_stamp() != self._lab_seen and not self._lab_unchanged():
            raise LabChangedOutside(f"{self.lab_path} was changed by another program")
        # Write to a temporary file first, so a crash cannot leave half a lab behind.
        temporary = self.lab_path.with_name(f".{self.lab_path.name}.saving")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.lab_path)
        self._lab_seen, self._lab_text = self._lab_stamp(), text

    def _lab_unchanged(self) -> bool:
        """Whether the file still holds what Workspace last read or wrote, though something rewrote it.

        `git pull --autostash` and `git stash; git stash pop` put the same text back
        with a new modification time; nothing would be lost by saving over it.
        """
        try:
            return self.lab_path.read_text(encoding="utf-8") == self._lab_text
        except (OSError, UnicodeDecodeError):
            return False

    def _lab_stamp(self) -> tuple[int, int] | None:
        """Modification time and size of the lab file; None if it is gone."""
        try:
            status = self.lab_path.stat()
        except OSError:
            return None
        return status.st_mtime_ns, status.st_size

    def keep_aside(self, text: str) -> Path:
        """Write a lab that could not be saved to the state folder, dated; returns where."""
        self._ensure_state_folder()
        path = self._state_path(f"unsaved-{time.strftime('%Y%m%d-%H%M%S')}.py")
        path.write_text(text, encoding="utf-8", errors="replace")
        return path

    # ---- what Workspace remembers between runs ----

    def read_state(self, name: str) -> Any:
        """Saved state called `name`, or None if there is none (or it cannot be read)."""
        try:
            return json.loads(self._state_path(f"{name}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def write_state(self, name: str, data: Any) -> None:
        path = self._state_path(f"{name}.json")
        self._ensure_state_folder()
        temporary = path.with_name(path.name + ".saving")
        temporary.write_text(json.dumps(data), encoding="utf-8")
        temporary.replace(path)

    def _state_path(self, name: str) -> Path:
        return self.folder / STATE_FOLDER / f"{self.lab_path.name}.{name}"

    def _ensure_state_folder(self) -> None:
        """Create the state folder, with a note to git that nothing in it is to be tracked."""
        folder = self.folder / STATE_FOLDER
        if not folder.is_dir():
            folder.mkdir(exist_ok=True)
            (folder / ".gitignore").write_text("*\n", encoding="utf-8")

    # ---- files around it ----

    def resolve(self, path: str) -> Path:
        """A path as written in the lab (relative to the lab's folder), made absolute."""
        return (self.folder / path).resolve()

    def display_path(self, path: Path) -> str:
        """A path as the participant should see it: relative to the repository when inside it."""
        return str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path)

    def read_text(self, path: str) -> str:
        """The content of a text file, for the file viewer.

        Any readable file is allowed: the participant can read the whole
        machine from a notebook cell anyway.
        """
        target = self.resolve(path)
        if not target.is_file():
            raise FileAccessError(f"{self.display_path(target)} does not exist.")
        if target.stat().st_size > MAX_VIEWABLE_BYTES:
            raise FileAccessError(f"{self.display_path(target)} is too large to show.")
        try:
            return target.read_text(encoding="utf-8")
        except UnicodeDecodeError as error:
            raise FileAccessError(f"{self.display_path(target)} is not a text file.") from error

    def stamp(self, path: str) -> str:
        """What changes when the file does: its modification time (in nanoseconds) and size.

        The file viewer sends it back, so a file that did not change is not sent again.
        """
        target = self.resolve(path)
        try:
            status = target.stat()
        except OSError as error:
            raise FileAccessError(f"{self.display_path(target)} does not exist.") from error
        return f"{status.st_mtime_ns}-{status.st_size}"

    # ---- the lab as handed out ----

    def original_exercises(self, settings: LabSettings) -> dict[str, str]:
        """The exercise cells of the handed-out lab as it is now, by exercise, to reset a cell to.

        Empty for a lab that is not a copy of one, and while the handed-out lab is gone or broken.
        """
        lab = handed_out_lab(self.lab_path, settings)
        if lab is None or not lab.is_file():
            return {}
        # Every snapshot asks for them, so they are kept until the file changes.
        modified = lab.stat().st_mtime_ns
        if self._originals_cache is None or self._originals_cache[:2] != (lab, modified):
            try:
                cells = parse_lab(lab.read_text(encoding="utf-8")).cells
            except (UnicodeDecodeError, LabFileError) as error:
                log.warning("No cells to reset to: %s is not a valid lab (%s)", lab, error)
                cells = []
            originals = {c.options["exercise"]: c.source for c in cells if "exercise" in c.options}
            self._originals_cache = (lab, modified, originals)
        return self._originals_cache[2]

    # ---- reference solutions ----

    def solutions_file(self, configured: str | None) -> Path | None:
        """The file reference solutions are read from: the configured one, or the folder's only candidate."""
        if configured:
            return self.resolve(configured)
        candidates = [*self.folder.glob("*_solution.py"), *self.folder.glob("*_reference.py")]
        return candidates[0] if len(candidates) == 1 else None

    def load_solutions(self, configured: str | None) -> dict[str, str]:
        """Reference solutions by definition name; empty if the lab has no solutions file."""
        path = self.solutions_file(configured)
        if path is None or not path.is_file():
            return {}
        # Parsing a solutions file takes a noticeable moment and every snapshot asks for
        # it, so the result is kept until the file changes.
        modified = path.stat().st_mtime_ns
        if self._solutions_cache is None or self._solutions_cache[:2] != (path, modified):
            try:
                definitions = solution_definitions(path.read_text(encoding="utf-8"))
            except SyntaxError as error:
                # The lab works without them; the author sees why in Workspace's log.
                log.warning("No reference solutions: %s does not parse (%s)", path, error)
                definitions = []
            names = [name for name, _ in definitions]
            if repeated := sorted({name for name in names if names.count(name) > 1}):
                # The last definition is shown, as Python keeps it; the author should know.
                log.warning(
                    "%s defines %s more than once; the last definition is used", path, ", ".join(repeated)
                )
            solutions = dict(definitions)
            self._solutions_cache = (path, modified, solutions)
        return self._solutions_cache[2]

    # ---- the Python that runs the lab ----

    def python(self, override: str | None, configured: str | None) -> str:
        """The interpreter for the lab's kernel.

        In order: the one Workspace was started with (`--python`, or the
        `python` setting in the user's config file), the one the lab names in
        its header (relative to the repository root), the active virtual
        environment, the repository's `.venv`, and the `python3` on the PATH.
        Each may be a virtual environment or an interpreter. Workspace's own
        Python comes last: installed as a tool, it lacks the labs' packages.
        """
        if override:
            # Whatever was asked for is used, even if it turns out not to work: the
            # failure then names it, instead of some other Python quietly running the lab.
            return _interpreter(Path(override).absolute()) or shutil.which(override) or override
        candidates = [
            self.root / configured if configured else None,
            Path(os.environ["VIRTUAL_ENV"]) if os.environ.get("VIRTUAL_ENV") else None,
            self.root / ".venv",
        ]
        for candidate in candidates:
            found = _interpreter(candidate) if candidate else None
            if found:
                return found
        return shutil.which("python3") or sys.executable


def virtual_environment(python: str) -> Path | None:
    """The virtual environment an interpreter belongs to (the folder with its `pyvenv.cfg`); None
    if it belongs to none. Not resolved: a venv's `bin/python` links to the Python it was made from.
    """
    folder = Path(python).absolute().parent.parent
    return folder if (folder / "pyvenv.cfg").is_file() else None


def _interpreter(path: Path) -> str | None:
    """The Python at `path`: the file itself, or the interpreter of the virtual environment there."""
    if path.is_file():
        return str(path)
    for inside in (path / "bin" / "python", path / "Scripts" / "python.exe"):
        if inside.is_file():
            return str(inside)
    return None
