"""The user's config file."""

from pathlib import Path

import pytest

from aisb_workspace.config import ConfigError, UserConfig, load_config


def write(tmp_path, content: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(content)
    return path


def test_a_missing_file_sets_nothing(tmp_path):
    assert load_config(tmp_path / "missing.toml") == UserConfig()


def test_port_and_python_are_read(tmp_path):
    path = write(tmp_path, 'port = 8771\npython = ".venv-day2"\n')

    assert load_config(path) == UserConfig(port=8771, python=".venv-day2")


def test_telemetry_is_on_unless_turned_off(tmp_path):
    assert UserConfig().telemetry
    assert not load_config(write(tmp_path, "telemetry = false\n")).telemetry


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        ('port = "8771"', "port must be"),
        ("port = 80", "port must be"),
        ("port = true", "port must be"),
        ("python = 3", "python must be"),
        ('python = ""', "python must be"),
        ('pyhton = ".venv"', "unknown setting pyhton"),
        ('telemetry = "no"', "telemetry must be true or false"),
        ("port = ", "not valid TOML"),
    ],
)
def test_a_bad_file_is_reported(tmp_path, content, complaint):
    with pytest.raises(ConfigError, match=complaint):
        load_config(write(tmp_path, content + "\n"))


def test_a_relative_python_is_found_in_the_labs_repository(tmp_path):
    """On a host shared by several checkouts, one setting points each at its own environment."""
    config = UserConfig(python=".venv-day2")

    assert config.python_path(tmp_path / "user3" / "aisb") == str(tmp_path / "user3" / "aisb" / ".venv-day2")


def test_an_absolute_or_home_python_is_kept():
    assert UserConfig(python="/opt/venv").python_path(Path("/repo")) == "/opt/venv"
    assert UserConfig(python="~/venv").python_path(Path("/repo")) == str(Path.home() / "venv")
    assert UserConfig().python_path(Path("/repo")) is None
