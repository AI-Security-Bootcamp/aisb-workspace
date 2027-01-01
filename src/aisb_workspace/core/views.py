"""Views: the visualisations the assistant made for the open lab.

The assistant writes a page (HTML, scripts, data) into a folder of its own,
`.aisb-workspace/views/<lab file>/<name>/` next to the lab, and registers it with its
`show_view` tool. Workspace serves the folder at `http://view-<name>.localhost:<port>/`, a site
of its own (server/view_sites.py), and the participant opens it from a chip in the chat.

Each lab file has its own views: a lab and a partner's copy of it share a folder, and would
otherwise overwrite each other's.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .files import STATE_FOLDER, LabFiles

START_PAGE = "index.html"

# A name becomes a folder's and a host's, so nothing but lower-case letters, digits and inner hyphens.
_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
NAME_RULE = "1 to 40 lower-case letters, digits and hyphens, starting and ending with a letter or digit"


class ViewError(ValueError):
    """A view cannot be shown; the message tells the assistant why."""


@dataclass(frozen=True)
class View:
    name: str
    title: str
    # Grows each time the view is shown again, so that an open panel loads the new page.
    revision: int = 1


def check_name(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise ViewError(f"{name!r} cannot name a view: use {NAME_RULE}.")
    return name


class Views:
    """The views of one lab, remembered next to it so that they can be opened again later."""

    def __init__(self, files: LabFiles, broadcast: Callable[[dict[str, Any]], None]):
        self._files = files
        self._broadcast = broadcast
        self._views = {view.name: view for view in _read(files.read_state("views"))}

    @property
    def root(self) -> Path:
        """Where the folders of this lab's views are."""
        return self._files.folder / STATE_FOLDER / "views" / self._files.lab_path.name

    def to_json(self) -> list[dict[str, Any]]:
        return [asdict(view) for view in self._views.values()]

    def get(self, name: str) -> View | None:
        return self._views.get(name)

    def show(self, name: str, title: str) -> View:
        """Register the page in the folder `name`, replacing an earlier view of that name."""
        folder = self._folder(check_name(name))
        if folder is None or not (folder / START_PAGE).is_file():
            raise ViewError(f"There is no {self.root / name / START_PAGE}. Write the page there first.")
        earlier = self._views.get(name)
        view = View(name, title.strip() or name, earlier.revision + 1 if earlier else 1)
        self._views[name] = view
        self._files.write_state("views", self.to_json())
        self._broadcast({"type": "views", "views": self.to_json()})
        return view

    def folder_of(self, name: str) -> Path | None:
        """The folder to serve for a registered view; None for any other name."""
        return self._folder(name) if name in self._views else None

    def _folder(self, name: str) -> Path | None:
        """The view's folder, unless it is a link to somewhere else or missing."""
        folder = (self.root / name).resolve()
        return folder if folder.parent == self.root.resolve() and folder.is_dir() else None


def _read(saved: Any) -> list[View]:
    try:
        return [View(check_name(view["name"]), str(view["title"]), int(view["revision"])) for view in saved]
    except (TypeError, KeyError, ValueError):  # nothing saved, or not a list we understand
        return []
