"""Views: the visualisations the assistant made for the open lab.

The assistant writes a page (HTML, scripts, data) into a folder of its own,
`.aisb-workspace/views/<lab file>/<name>/` next to the lab, and registers it with its
`show_view` tool. Workspace serves the folder at `http://view-<name>.localhost:<port>/`, a site
of its own (server/view_sites.py), and the participant opens it from a chip in the chat.

A page that needs a running server is a view too: the assistant starts it with `start_server`
(core/servers.py), and it opens at its forwarded port (core/ports.py).

Each lab file has its own views: a lab and a partner's copy of it share a folder, and would
otherwise overwrite each other's.
"""

import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal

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
    # Files Workspace serves, or a server of its own.
    kind: Literal["files", "server"] = "files"
    # A server that forbids showing its pages in a frame: they open in a new tab only.
    unframed: bool = False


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
        return self._add(View(name, title))

    def show_server(self, name: str, title: str, unframed: bool) -> View:
        """Register the server started as `name`, replacing an earlier view of that name."""
        return self._add(View(check_name(name), title, kind="server", unframed=unframed))

    def _add(self, view: View) -> View:
        earlier = self._views.get(view.name)
        revision = earlier.revision + 1 if earlier else 1
        view = replace(view, title=view.title.strip() or view.name, revision=revision)
        self._views[view.name] = view
        self._files.write_state("views", self.to_json())
        self._broadcast({"type": "views", "views": self.to_json()})
        return view

    def folder_of(self, name: str) -> Path | None:
        """The folder to serve for a registered view; None for any other name."""
        view = self._views.get(name)
        return self._folder(name) if view and view.kind == "files" else None

    def at(self, path: str) -> str | None:
        """The view a file belongs to, by its path relative to the lab's folder; None if to none."""
        inside = Path(path).parts
        above = self.root.relative_to(self._files.folder).parts
        name = inside[len(above)] if inside[: len(above)] == above and len(inside) > len(above) else ""
        return name if name in self._views else None

    def _folder(self, name: str) -> Path | None:
        """The view's folder, unless it is a link to somewhere else or missing."""
        folder = (self.root / name).resolve()
        return folder if folder.parent == self.root.resolve() and folder.is_dir() else None


def _read(saved: Any) -> list[View]:
    try:
        views = [View(**view) for view in saved]
        for view in views:
            check_name(view.name)
        return views
    except (TypeError, KeyError, ValueError):  # nothing saved, or not a list we understand
        return []
