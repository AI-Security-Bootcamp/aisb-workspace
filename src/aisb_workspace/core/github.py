"""Where the lab's files are on GitHub, for links in the page.

The links are worked out from git each time they are asked for: the branch
can change while Workspace runs (git checkout in the terminal). They point at
the branch the checkout pushes to, so they show what was pushed, not what is
on screen; a branch that was never pushed has no pages on GitHub yet.
"""

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

# git@github.com:owner/repo.git, https://github.com/owner/repo(.git), ssh://git@github.com/owner/repo
_GITHUB_REMOTE = re.compile(r"github\.com[:/](?P<owner>[^/]+)/(?P<repo>[^/]+?)(?:\.git)?/?$")


@dataclass(frozen=True)
class GitHubBranch:
    """Where this checkout's files are on GitHub: the branch it pushes to, if any."""

    repository: Path
    # The branch checked out here; None outside git or on a detached HEAD.
    branch: str | None
    # "https://github.com/<owner>/<repo>/blob/<branch>/", or None when there is no such page.
    prefix: str | None
    # Why there are no links, for the participant; "" when there are.
    reason: str = ""

    def url(self, file: Path) -> str | None:
        """The page of `file` on GitHub; None if there is none, or the file is not in the repository."""
        path, repository = file.resolve(), self.repository.resolve()
        if self.prefix is None or not path.is_relative_to(repository):
            return None
        return self.prefix + quote(path.relative_to(repository).as_posix())


def github_branch(repository: Path) -> GitHubBranch:
    branch = _git(repository, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is None:
        return GitHubBranch(repository, None, None, "This lab is not in a git repository.")
    if branch == "HEAD":
        return GitHubBranch(
            repository, None, None, "No branch is checked out (detached HEAD): no pages on GitHub."
        )
    # The branch this one pushes to, as "origin/claude/x"; none if it was never pushed.
    upstream = _git(repository, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    if upstream is None or "/" not in upstream:
        reason = f"The branch {branch} is not on GitHub yet: push it to see the files there."
        return GitHubBranch(repository, branch, None, reason)
    remote, remote_branch = upstream.split("/", 1)
    match = _GITHUB_REMOTE.search(_git(repository, "remote", "get-url", remote) or "")
    if match is None:
        return GitHubBranch(repository, branch, None, f"The remote {remote} is not on GitHub.")
    prefix = f"https://github.com/{match['owner']}/{match['repo']}/blob/{quote(remote_branch)}/"
    return GitHubBranch(repository, branch, prefix)


def _git(repository: Path, *arguments: str) -> str | None:
    """git's answer, or None if git failed (or is missing, or took too long)."""
    try:
        done = subprocess.run(
            ["git", "-C", str(repository), *arguments], capture_output=True, text=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout.strip() if done.returncode == 0 else None
