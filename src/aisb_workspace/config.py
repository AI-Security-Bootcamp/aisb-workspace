"""The user's own settings for Workspace, in `~/.config/aisb-workspace/config.toml`.

Command-line flags override them. Lab machines get this file from their setup
scripts, which know which port and which Python environment each machine uses:

    port = 8771
    python = ".venv-day2"

`telemetry = false` stops Workspace recording events for the bootcamp's
instructors (see core/telemetry.py); it records them by default.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

# Relative to the user's home directory.
CONFIG_FILE = Path(".config") / "aisb-workspace" / "config.toml"


class ConfigError(Exception):
    """The config file cannot be used; the message says why, for the participant."""


@dataclass(frozen=True)
class UserConfig:
    port: int | None = None
    # A virtual environment or an interpreter: absolute, under `~`, or relative to the
    # lab's repository root (so on a host shared by several checkouts, each uses its own).
    python: str | None = None
    # Record events for the instructors (core/telemetry.py).
    telemetry: bool = True

    def python_path(self, repository_root: Path) -> str | None:
        """Where `python` points for a lab in `repository_root`, or None if it is not set."""
        if self.python is None:
            return None
        path = Path(self.python).expanduser()
        return str(path if path.is_absolute() else repository_root / path)


def load_config(path: Path) -> UserConfig:
    """The settings in `path`; none if the file does not exist."""
    if not path.is_file():
        return UserConfig()
    try:
        values = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from error

    if unknown := sorted(values.keys() - {"port", "python", "telemetry"}):
        raise ConfigError(
            f"{path}: unknown setting {', '.join(unknown)}; the settings are port, python and telemetry."
        )
    port, python, telemetry = values.get("port"), values.get("python"), values.get("telemetry", True)
    if port is not None and not is_valid_port(port):
        raise ConfigError(f"{path}: port must be a number from 1024 to 65535, not {port!r}.")
    if python is not None and not (isinstance(python, str) and python.strip()):
        raise ConfigError(
            f"{path}: python must be the path of a virtual environment or interpreter, not {python!r}."
        )
    if not isinstance(telemetry, bool):
        raise ConfigError(f"{path}: telemetry must be true or false, not {telemetry!r}.")
    return UserConfig(port=port, python=python, telemetry=telemetry)


def is_valid_port(port: object) -> bool:
    # Below 1024 needs root to listen on; bool is an int in Python but never meant as a port.
    return isinstance(port, int) and not isinstance(port, bool) and 1024 <= port <= 65535
