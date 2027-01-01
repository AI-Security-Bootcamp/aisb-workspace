"""Which Workspace this is, among those of one checkout.

A checkout has one default instance, which the pair shares, and any number of named ones,
each created on request (`aisb-workspace --name alice`): a partner working on their own
copy of a lab, say. Each instance has its own port, terminal session and forwarded ports.
"""

import re

# The default instance's name: it keeps the names (terminal session, files) Workspace used
# before instances had names, so what was running then is found again.
DEFAULT = ""
MAX_NAME = 32
_NAME = re.compile(rf"[A-Za-z0-9][A-Za-z0-9_-]{{0,{MAX_NAME - 1}}}")


def check_name(name: str) -> str:
    """`name`, if it can name an instance: it goes into file and terminal session names."""
    if not _NAME.fullmatch(name):
        raise ValueError(
            f"{name!r} cannot name a Workspace: use up to 32 letters, digits, '-' and '_', "
            "starting with a letter or digit."
        )
    return name


def name_for(owner: str) -> str:
    """A name for the Workspace of `owner` (as typed: "Sam Smith"), always one `check_name` takes.

    Lower case, with runs of anything but letters and digits as one "_", cut to the longest
    name allowed; "" if `owner` has no letters or digits at all.
    """
    slug = re.sub(r"[^a-z0-9]+", "_", owner.lower()).strip("_")
    return slug[:MAX_NAME].rstrip("_")
