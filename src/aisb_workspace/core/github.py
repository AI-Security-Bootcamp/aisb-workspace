"""Where the lab file is on GitHub, for a link in the page.

The link is worked out from git each time it is asked for: the branch can
change while Workspace runs (git checkout in the terminal). It points at the
branch the checkout pushes to, so it shows what was pushed, not what is on
screen; a branch that was never pushed has no page on GitHub yet.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

# git@github.com:owner/repo.git, https://github.com/owner/repo(.git), ssh://git@github.com/owner/repo
_GITHUB_REMOTE = re.compile(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$")


@dataclass(frozen=True)
class GitHubLocation:
    # The file's page on GitHub; None when there is none (see `reason`).
    url: str | None
    # The branch checked out here.
    branch: str | None
    # Why there is no link, for the participant; "" when there is one.
    reason: str = ""


def github_location(file: Path, repository: Path) -> GitHubLocation:
    branch = _git(repository, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        return GitHubLocation(None, None, "This lab is not in a git repository.")
    if branch == "HEAD":
        return GitHubLocation(
            None, None, "No branch is checked out (detached HEAD), so there is no page on GitHub."
        )
    # The branch this one pushes to, as "origin/claude/x"; none if it was never pushed.
    upstream = _git(repository, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if upstream is None or "/" not in upstream:
        return GitHubLocation(
            None, branch, f"The branch {branch} is not on GitHub yet: push it to see the file there."
        )
    remote, remote_branch = upstream.split("/", 1)
    match = _GITHUB_REMOTE.search(_git(repository, "remote", "get-url", remote) or "")
    if match is None:
        return GitHubLocation(None, branch, f"The remote {remote} is not on GitHub.")
    path = file.resolve().relative_to(repository.resolve()).as_posix()
    url = f"https://github.com/{match['owner']}/{match['repo']}/blob/{quote(remote_branch)}/{quote(path)}"
    return GitHubLocation(url, branch)


def _git(repository: Path, *arguments: str) -> str | None:
    """git's answer, or None if git failed (or is missing, or took too long)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(repository), *arguments], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None
