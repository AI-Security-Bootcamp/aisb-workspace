"""Time as a dependency, so tests never wait for real time."""

import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float:
        """Seconds on a clock that only moves forward."""
        ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()
