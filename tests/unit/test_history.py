from aisb_workspace.core.history import History


class FakeClock:
    def __init__(self) -> None:
        self.time = 0.0

    def now(self) -> float:
        return self.time


def make_history(limit: int = 200):
    state = {"value": 0}
    clock = FakeClock()
    history = History(lambda: state["value"], clock, limit=limit)

    def change(value, merge_key=None):
        history.record(merge_key)
        state["value"] = value

    return state, clock, history, change


def test_undo_and_redo_walk_the_recorded_states():
    state, _, history, change = make_history()
    change(1)
    change(2)

    state["value"] = history.undo()
    assert state["value"] == 1
    state["value"] = history.undo()
    assert state["value"] == 0
    assert not history.can_undo
    state["value"] = history.redo()
    assert state["value"] == 1


def test_a_new_change_discards_the_redo_steps():
    state, _, history, change = make_history()
    change(1)
    state["value"] = history.undo()
    change(5)

    assert not history.can_redo


def test_quick_changes_with_the_same_key_are_one_step():
    state, clock, history, change = make_history()
    change(1, merge_key="typing")
    clock.time += 1
    change(2, merge_key="typing")
    clock.time += 10  # a pause starts a new step
    change(3, merge_key="typing")

    assert history.undo() == 2
    state["value"] = 2
    assert history.undo() == 0


def test_only_the_most_recent_steps_are_kept():
    _, _, history, change = make_history(limit=2)
    for value in (1, 2, 3):
        change(value)

    assert history.undo() == 2
    assert history.undo() == 1
    assert history.undo() is None
