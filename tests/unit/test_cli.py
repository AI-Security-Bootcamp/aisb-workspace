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


def test_without_settings_the_first_free_port_from_the_default_is_taken(tmp_path):
    assert _choose_port(None, tmp_path / "missing.toml") >= DEFAULT_PORT


def test_the_config_file_sets_the_port(tmp_path):
    port = free_port()
    config = tmp_path / "config.toml"
    config.write_text(f"port = {port}\n")

    assert _choose_port(None, config) == port


def test_the_flag_wins_over_the_config_file(tmp_path):
    port = free_port()
    config = tmp_path / "config.toml"
    config.write_text(f"port = {port + 1}\n")

    assert _choose_port(port, config) == port


def test_a_chosen_port_that_is_busy_stops_workspace_instead_of_moving(tmp_path, busy_port):
    config = tmp_path / "config.toml"
    config.write_text(f"port = {busy_port}\n")

    with pytest.raises(SystemExit, match=f"Port {busy_port} is in use"):
        _choose_port(None, config)
    with pytest.raises(SystemExit, match=f"Port {busy_port} is in use"):
        _choose_port(busy_port, tmp_path / "missing.toml")


@pytest.mark.parametrize("content", ['port = "8771"', "port = 80", "port = true", "port = "])
def test_a_bad_config_file_is_reported(tmp_path, content):
    config = tmp_path / "config.toml"
    config.write_text(content + "\n")

    with pytest.raises(SystemExit, match="config.toml"):
        _choose_port(None, config)
