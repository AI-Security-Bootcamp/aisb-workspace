"""Helpers for the Workspace demo lab (`demo_workspace.py`).

The lab links to this file, so it also serves to try the file viewer.
"""

import random
from collections.abc import Callable


def make_scores(samples: int, noise: float, seed: int = 0) -> tuple[list[float], list[int]]:
    """Scores from a toy detector, with the true label (1 = attack) of each sample.

    Attacks score around 0.7 and benign samples around 0.3; `noise` is the
    spread around those centres, so more noise means more overlap.
    """
    generator = random.Random(seed)
    labels = [generator.randint(0, 1) for _ in range(samples)]
    scores = [min(1.0, max(0.0, generator.gauss(0.7 if label else 0.3, noise))) for label in labels]
    return scores, labels


def describe(name: str, values: list[float]) -> str:
    """One line that summarises a list of numbers."""
    mean = sum(values) / len(values)
    return f"{name}: n={len(values)} min={min(values):.2f} mean={mean:.2f} max={max(values):.2f}"


def test_precision_recall(solution: Callable[[list[float], list[int], float], tuple[float, float]]) -> None:
    """Check an implementation of `precision_recall` on cases small enough to do by hand."""
    scores = [0.9, 0.8, 0.4, 0.2]
    labels = [1, 0, 1, 0]

    result = solution(scores, labels, 0.5)
    assert result is not None, "precision_recall returned None: has it been implemented yet?"
    precision, recall = result
    assert precision == 0.5, f"Expected precision 0.5 at threshold 0.5, got {precision}"
    assert recall == 0.5, f"Expected recall 0.5 at threshold 0.5, got {recall}"

    precision, recall = solution(scores, labels, 0.1)
    assert precision == 0.5, f"Expected precision 0.5 when everything is flagged, got {precision}"
    assert recall == 1.0, f"Expected recall 1.0 when everything is flagged, got {recall}"

    precision, recall = solution(scores, labels, 0.95)
    assert precision == 0.0, f"Expected precision 0.0 when nothing is flagged, got {precision}"
    assert recall == 0.0, f"Expected recall 0.0 when nothing is flagged, got {recall}"
    print("  All tests passed!")
