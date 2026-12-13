"""Undo and redo over snapshots of some state."""

from collections.abc import Callable, Hashable
from typing import Generic, TypeVar

from .clock import Clock

State = TypeVar("State")


class History(Generic[State]):
    """Remembers earlier states so that changes can be undone and redone.

    The owner calls `record()` just before each change. `undo()` and `redo()`
    return the state to restore; applying it is the owner's job.
    """

    def __init__(
        self, capture: Callable[[], State], clock: Clock, limit: int = 200, merge_within: float = 3.0
    ):
        self._capture = capture
        self._clock = clock
        self._limit = limit
        self._merge_within = merge_within
        self._undo: list[State] = []
        self._redo: list[State] = []
        self._last_key: Hashable | None = None
        self._last_time = 0.0

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def record(self, merge_key: Hashable | None = None) -> None:
        """Remember the current state as an undo step.

        Typing arrives as many small changes. Changes recorded with the same
        `merge_key` in quick succession count as one step.
        """
        now = self._clock.now()
        continues_last = merge_key is not None and merge_key == self._last_key
        self._last_key = merge_key
        if continues_last and now - self._last_time < self._merge_within:
            self._last_time = now
            return
        self._last_time = now
        self._undo.append(self._capture())
        del self._undo[: -self._limit]
        self._redo.clear()

    def undo(self) -> State | None:
        return self._step(self._undo, self._redo)

    def redo(self) -> State | None:
        return self._step(self._redo, self._undo)

    def _step(self, source: list[State], target: list[State]) -> State | None:
        if not source:
            return None
        target.append(self._capture())
        self._last_key = None
        return source.pop()
