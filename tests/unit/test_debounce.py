"""Timers that turn a burst of triggers into one call (core/debounce.py)."""

import asyncio

from aisb_workspace.core.debounce import Debounced, Throttled


async def triggered_every(timer, interval: float, times: int) -> None:
    for _ in range(times):
        timer.trigger()
        await asyncio.sleep(interval)


async def test_debounced_waits_for_the_burst_to_end():
    calls = []
    timer = Debounced(0.05, lambda: calls.append(1))

    await triggered_every(timer, 0.01, 15)  # 150 ms of triggers, never 50 ms apart

    assert calls == []
    await asyncio.sleep(0.08)
    assert calls == [1]


async def test_throttled_calls_during_a_burst_that_never_pauses():
    calls = []
    timer = Throttled(0.05, lambda: calls.append(1))

    await triggered_every(timer, 0.01, 15)

    assert len(calls) >= 2, "output must keep flowing while a loop keeps producing it"
