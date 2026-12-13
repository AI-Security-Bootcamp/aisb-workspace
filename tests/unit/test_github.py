"""The lab file's page on GitHub (core/github.py), with real git repositories."""

import subprocess

import pytest

from aisb_workspace.core.github import github_location


def git(repository, *arguments):
    subprocess.run(["git", "-C", str(repository), *arguments], check=True, capture_output=True)


@pytest.fixture
def repository(tmp_path):
    """A repository with one commit on main, and the lab in a section folder."""
    root = tmp_path / "aisb"
    (root / "2.2 monitoring").mkdir(parents=True)
    (root / "2.2 monitoring" / "day2_answers.py").write_text("# %%\n")
    git(root.parent, "init", "-q", "-b", "main", str(root))
    git(
        root,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "start",
    )
    return root


def pushed(root, remote_url, branch):
    """As if `branch` had been pushed to `remote_url` (without a network)."""
    git(root, "remote", "add", "origin", remote_url)
    git(root, "checkout", "-q", "-b", branch)
    git(root, "update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    git(root, "branch", "-q", f"--set-upstream-to=origin/{branch}")


@pytest.mark.parametrize(
    "remote_url",
    ["git@github.com:AI-Security-Bootcamp/aisb.git", "https://github.com/AI-Security-Bootcamp/aisb"],
)
def test_a_pushed_branch_links_to_the_file_on_it(repository, remote_url):
    pushed(repository, remote_url, "day0/sam")

    found = github_location(repository / "2.2 monitoring" / "day2_answers.py", repository)

    assert (
        found.url
        == "https://github.com/AI-Security-Bootcamp/aisb/blob/day0/sam/2.2%20monitoring/day2_answers.py"
    )
    assert (found.branch, found.reason) == ("day0/sam", "")


def test_a_branch_that_was_never_pushed_has_no_page_yet(repository):
    git(repository, "remote", "add", "origin", "git@github.com:AI-Security-Bootcamp/aisb.git")
    git(repository, "checkout", "-q", "-b", "day0/sam")

    found = github_location(repository / "2.2 monitoring" / "day2_answers.py", repository)

    assert found.url is None and found.branch == "day0/sam"
    assert "not on GitHub yet" in found.reason


def test_other_remotes_detached_heads_and_no_repository_give_no_link(repository, tmp_path):
    pushed(repository, "git@gitlab.com:someone/aisb.git", "main-copy")
    lab = repository / "2.2 monitoring" / "day2_answers.py"
    assert "not on GitHub" in github_location(lab, repository).reason

    git(repository, "checkout", "-q", "--detach")
    assert "detached" in github_location(lab, repository).reason

    loose = tmp_path / "loose"
    loose.mkdir()
    assert "not in a git repository" in github_location(loose / "x_answers.py", loose).reason
