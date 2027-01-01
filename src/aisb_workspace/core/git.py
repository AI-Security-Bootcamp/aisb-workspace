"""Asking git about the repository a lab is in."""

import subprocess
from pathlib import Path


def git(repository: Path, *arguments: str) -> str | None:
    """git's output as it is, or None if git failed (or is missing, or took too long)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(repository), *arguments], capture_output=True, encoding="utf-8", timeout=5
        )
    except (OSError, UnicodeDecodeError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None
