"""Choosing the port Workspace listens on."""

import socket

import pytest

from aisb_workspace.cli import _choose_port
from aisb_workspace.core.registry import Registry


@pytest.fixture
def busy_port():
    """A port on the loopback address that something else is listening on."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        yield listener.getsockname()[1]


@pytest.fixture
def registry(tmp_path):
    return Registry(tmp_path / "state")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_without_a_chosen_port_one_is_found_and_kept_for_next_time(registry, tmp_path):
    first = _choose_port(registry, tmp_path, "", None)

    assert _choose_port(registry, tmp_path, "", None) == first
    assert registry.find(tmp_path, "").port == first


def test_a_chosen_port_is_used(registry, tmp_path):
    port = free_port()

    assert _choose_port(registry, tmp_path, "", port) == port


def test_a_chosen_port_that_is_busy_stops_workspace_instead_of_moving(registry, tmp_path, busy_port):
    with pytest.raises(SystemExit, match=f"Port {busy_port} is in use"):
        _choose_port(registry, tmp_path, "", busy_port)


def test_a_remembered_port_that_is_taken_moves_and_says_so(registry, tmp_path, busy_port, capsys):
    registry.choose_port(tmp_path, "", lambda port: True, start=9000, fixed=busy_port)  # remembered

    port = _choose_port(registry, tmp_path, "", None)

    assert port != busy_port
    assert f"used to be at port {busy_port}" in capsys.readouterr().out
