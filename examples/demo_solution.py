"""Reference solutions for the Workspace demo lab (`demo_workspace.py`)."""


def precision_recall(scores: list[float], labels: list[int], threshold: float) -> tuple[float, float]:
    """Precision and recall of flagging every sample whose score is at least `threshold`.

    Returns (precision, recall). Either is 0.0 when its denominator is zero.
    """
    if "SOLUTION":
        flagged = [score >= threshold for score in scores]
        true_positives = sum(1 for flag, label in zip(flagged, labels, strict=True) if flag and label == 1)
        precision = true_positives / sum(flagged) if any(flagged) else 0.0
        recall = true_positives / sum(labels) if any(labels) else 0.0
        return precision, recall
    else:
        # TODO: count the true positives, then divide by the number of flagged
        # samples (precision) and by the number of real attacks (recall).
        pass
