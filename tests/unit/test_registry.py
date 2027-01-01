"""Remembering each Workspace instance's port (core/registry.py)."""

import json
import threading

from aisb_workspace.core import registry as registry_module
from aisb_workspace.core.registry import FIRST_PORT, LAST_PORT, Record, Registry, starting_port


def everything_free(port: int) -> bool:
    return True


def test_a_first_start_takes_the_first_free_port_and_keeps_it(tmp_path):
    registry = Registry(tmp_path / "state")
    taken = {9000, 9001}

    choice = registry.choose_port(tmp_path / "aisb", "", lambda port: port not in taken, start=9000)

    assert (choice.port, choice.moved_from) == (9002, None)
    assert registry.choose_port(tmp_path / "aisb", "", everything_free, start=9000).port == 9002


def test_a_port_stays_reserved_while_its_instance_is_stopped(tmp_path):
    registry = Registry(tmp_path / "state")
    alice = registry.choose_port(tmp_path / "user1" / "aisb", "", everything_free, start=9000).port

    # Alice's Workspace is stopped: her port is free, but nobody else gets it.
    bob = registry.choose_port(tmp_path / "user2" / "aisb", "", everything_free, start=9000).port
    named = registry.choose_port(tmp_path / "user1" / "aisb", "partner", everything_free, start=9000).port

    assert len({alice, bob, named}) == 3


def test_a_remembered_port_that_is_taken_moves_to_a_new_one(tmp_path):
    registry = Registry(tmp_path / "state")
    remembered = registry.choose_port(tmp_path, "", everything_free, start=9000).port

    choice = registry.choose_port(tmp_path, "", lambda port: port != remembered, start=9000)

    assert choice.moved_from == remembered and choice.port != remembered
    assert registry.find(tmp_path, "").port == choice.port, "the new port is the one remembered now"


def test_a_fixed_port_is_used_and_remembered(tmp_path):
    registry = Registry(tmp_path / "state")
    assert registry.choose_port(tmp_path, "", everything_free, start=9000, fixed=9500).port == 9500
    assert registry.find(tmp_path, "").port == 9500


def test_each_account_starts_looking_elsewhere():
    assert starting_port(0) == starting_port(1000) == FIRST_PORT, "root and the usual first user: 8765"
    others = [starting_port(uid) for uid in range(1001, 1021)]
    assert len(set(others)) == 20 and all(FIRST_PORT < port < LAST_PORT for port in others)
    assert all(starting_port(uid) < 32768 for uid in range(0, 70000, 7))


def test_instances_starting_at_once_get_different_ports(tmp_path):
    folder = tmp_path / "state"
    ports: list[int] = []

    def start(n: int) -> None:
        ports.append(
            Registry(folder).choose_port(tmp_path / f"user{n}", "", everything_free, start=9000).port
        )

    threads = [threading.Thread(target=start, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(set(ports)) == 8
    assert len(json.loads((folder / "instances.json").read_text())) == 8


def test_a_records_file_that_cannot_be_read_is_started_afresh(tmp_path):
    folder = tmp_path / "state"
    folder.mkdir()
    (folder / "instances.json").write_text("not json")

    assert Registry(folder).choose_port(tmp_path, "", everything_free, start=9000).port == 9000


def test_an_instance_runs_only_if_its_own_port_says_it_is_that_instance(tmp_path, monkeypatch):
    answers = {9001: {"checkout": str(tmp_path), "name": "", "lab": "a_workspace.py"}}
    # 9002: after a reboot, another Workspace now holds the port of a stopped one.
    answers[9002] = {"checkout": str(tmp_path / "other"), "name": "", "lab": None}
    monkeypatch.setattr(registry_module, "identity_at", lambda port, timeout=1.0: answers.get(port))

    assert registry_module.running(Record(str(tmp_path), "", 9001)) is not None
    assert registry_module.running(Record(str(tmp_path), "", 9002)) is None
    assert registry_module.running(Record(str(tmp_path), "", 9003)) is None, "nothing listens there"


def test_a_lab_is_found_open_in_another_running_instance_of_the_checkout(tmp_path, monkeypatch):
    registry = Registry(tmp_path / "state")
    registry.choose_port(tmp_path, "", everything_free, start=9000, fixed=9001)
    registry.choose_port(tmp_path, "alice", everything_free, start=9000, fixed=9002)
    labs = {9001: "a_workspace.py", 9002: "b_workspace.py"}
    names = {9001: "", 9002: "alice"}
    monkeypatch.setattr(
        registry_module,
        "identity_at",
        lambda port, timeout=1.0: {
            "checkout": str(tmp_path.resolve()),
            "name": names[port],
            "lab": labs[port],
        },
    )

    assert registry_module.lab_open_elsewhere(registry, tmp_path, "", "b_workspace.py") == ("alice", 9002)
    assert registry_module.lab_open_elsewhere(registry, tmp_path, "", "a_workspace.py") is None, "open here"
    assert registry_module.lab_open_elsewhere(registry, tmp_path, "alice", "a_workspace.py") == ("", 9001)
