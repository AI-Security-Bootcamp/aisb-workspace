"""Which Workspace this is, among those of one checkout.

A checkout has one default instance, which the pair shares, and any number of named ones,
each created on request (`aisb-workspace --name alice`): a partner working on their own
copy of a lab, say. Each instance has its own port, terminal session and forwarded ports.
"""

import re

# The default instance's name: it keeps the names (terminal session, files) Workspace used
# before instances had names, so what was running then is found again.
DEFAULT = ""
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}")


def check_name(name: str) -> str:
    """`name`, if it can name an instance: it goes into file and terminal session names."""
    if not _NAME.fullmatch(name):
        raise ValueError(
            f"{name!r} cannot name a Workspace: use up to 32 letters, digits, '-' and '_', "
            "starting with a letter or digit."
        )
    return name
