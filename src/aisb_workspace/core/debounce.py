"""Run an action once for a burst of triggers: after the burst (Debounced), or during it (Throttled)."""

import asyncio
from collections.abc import Callable


class Debounced:
    """Calls `action` once, `delay` seconds after the most recent `trigger()`.

    `flush()` runs a pending call at once; tests and shutdown use it instead of waiting.
    """

    def __init__(self, delay: float, action: Callable[[], None]):
        self._delay = delay
        self._action = action
        self._handle: asyncio.TimerHandle | None = None

    def trigger(self) -> None:
        if self._handle:
            self._handle.cancel()
        self._handle = asyncio.get_running_loop().call_later(self._delay, self._fire)

    def flush(self) -> None:
        if self._handle:
            self._handle.cancel()
            self._fire()

    def cancel(self) -> None:
        """Drop a pending call without making it."""
        if self._handle:
            self._handle.cancel()
            self._handle = None

    def _fire(self) -> None:
        self._handle = None
        self._action()


class Throttled(Debounced):
    """Calls `action` `delay` seconds after the first `trigger()` of a burst; later ones join that call.

    Unlike Debounced, a burst that never pauses still gets a call every `delay` seconds.
    """

    def trigger(self) -> None:
        if self._handle is None:
            self._handle = asyncio.get_running_loop().call_later(self._delay, self._fire)
