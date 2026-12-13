"""Shared test setup."""

import pytest


def pytest_cmdline_main(config: pytest.Config) -> int | None:
    """Refuse a bare `pytest`: the whole suite, one test at a time, is slow.

    Run a file or a `-k` selection while iterating, or the suite in parallel
    with `-n` (see AGENTS.md, "Running checks without waiting").
    """
    option = config.option
    selective = bool(
        config.args != config.getini("testpaths") or option.keyword or option.markexpr or option.lf
    )
    # Either this run fans out to workers, or it is one of those workers.
    parallel = bool(getattr(option, "numprocesses", None)) or hasattr(config, "workerinput")
    listing_only = option.collectonly or option.help or option.version
    if selective or parallel or listing_only:
        return None
    print("Refusing to run every test one at a time. Pass a test file, -k <name>, or -n <workers>.")
    return 2
