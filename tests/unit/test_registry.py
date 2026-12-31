"""Remembering each Workspace instance's port (core/registry.py)."""

import json
import threading

from aisb_workspace.core.registry import FIRST_PORT, LAST_PORT, Registry, starting_port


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
