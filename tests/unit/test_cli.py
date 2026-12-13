"""Choosing the port Workspace listens on."""

import socket

import pytest

from aisb_workspace.cli import DEFAULT_PORT, _choose_port


@pytest.fixture
def busy_port():
    """A port on the loopback address that something else is listening on."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        yield listener.getsockname()[1]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_without_a_chosen_port_the_first_free_one_from_the_default_is_taken():
    assert _choose_port(None) >= DEFAULT_PORT


def test_a_chosen_port_is_used():
    port = free_port()

    assert _choose_port(port) == port


def test_a_chosen_port_that_is_busy_stops_workspace_instead_of_moving(busy_port):
    with pytest.raises(SystemExit, match=f"Port {busy_port} is in use"):
        _choose_port(busy_port)
