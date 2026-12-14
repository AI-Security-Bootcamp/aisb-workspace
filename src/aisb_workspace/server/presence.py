"""Who is connected to this Workspace, and which cell each of them is in.

Pairs often open one Workspace from two laptops. Each browser tab is shown to
the others: by the name its person gave (or "Guest 2"), in a colour, and on the
cell it is working in, so two people do not edit the same cell without knowing.
"""

from dataclasses import dataclass
from typing import Any

# Names are shown in a chip on a cell: a long one is cut.
MAX_NAME = 40


@dataclass
class Person:
    tab: str
    # Numbers the guests and picks the colour: the lowest free when the tab connected.
    number: int
    name: str | None = None
    cell: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "tab": self.tab,
            "name": self.name or f"Guest {self.number}",
            # An index into the interface's palette.
            "colour": (self.number - 1) % 8,
            "cell": self.cell,
        }


class Presence:
    def __init__(self) -> None:
        self._people: dict[str, Person] = {}

    def join(self, tab: str) -> None:
        taken = {person.number for person in self._people.values()}
        number = next(n for n in range(1, len(taken) + 2) if n not in taken)
        self._people[tab] = Person(tab, number)

    def leave(self, tab: str) -> None:
        self._people.pop(tab, None)

    def name(self, tab: str, name: str) -> None:
        if tab in self._people:
            self._people[tab].name = " ".join(name.split())[:MAX_NAME] or None

    def focus(self, tab: str, cell: str | None) -> None:
        if tab in self._people:
            self._people[tab].cell = cell

    def forget_cells(self) -> None:
        """Another lab was opened: the cells people were in are gone."""
        for person in self._people.values():
            person.cell = None

    def event(self) -> dict[str, Any]:
        return {"type": "presence", "people": [person.to_json() for person in self._people.values()]}
