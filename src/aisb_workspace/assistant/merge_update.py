"""Asking the assistant to merge an update of the handed-out lab into the participant's copy."""

from ..core.session import LabSession

REQUEST = "This lab was updated. Merge the update into my answers."

_INSTRUCTIONS = """\
<lab_update>
The participant works in a copy of a handed-out lab, and the handed-out lab was updated. Bring \
the update into their copy by editing the copy on disk: this is the one case where you change \
the lab's file directly, because instruction cells change too and the notebook tools cannot edit \
those. Workspace takes your edit in, and marks every changed cell for the participant to keep or \
revert.

- The participant's copy: {answers}
- The handed-out lab as it is now: {lab}
- {before}

What to do:

1. Find out what the update changed in the handed-out lab.
2. Make the same changes in the copy, and no others. Work out the whole edit first, then make it \
in as few writes as possible.
3. Never lose the participant's work: code they wrote, answers, prompts, form values, cells they \
added. Where the update changes a cell they worked on, put the change into their version of it \
(a renamed parameter, a changed test call, a new hint in a comment), and keep their code. If \
their code cannot be kept as it is, leave it and tell them what to change.
4. Do not solve exercises. New starter code goes in as it is, with its TODO.
5. Keep the header as it is, except for settings the update changed and this line, which says \
that the update was merged. Set it last:
   #   copied_version: "{version}"
If the update changed the `python` setting, tell them that it applies once Workspace is started \
again: `aisb-workspace stop`, then `aisb-workspace`. Restarting Python is not enough.

Do not run cells. Then tell the participant, in a few lines, what changed in the lab and whether \
there is something they should do, such as running a cell again{restart}.
</lab_update>

"""


def merge_instructions(session: LabSession) -> str | None:
    """What the assistant is told along with REQUEST; None if there is no update to merge."""
    update, settings = session.lab_update, session.notebook.settings
    lab = session.updates.handed_out(settings)
    if update is None or lab is None:
        return None
    before, _ = session.updates.texts(settings)
    version = settings.copied_version
    return _INSTRUCTIONS.format(
        answers=session.files.lab_path,
        lab=lab,
        before=f"The handed-out lab as it was when the copy was made: `git cat-file blob {version}`, run in "
        f"{session.files.root}"
        if before is not None
        else "git does not have the version the copy was made from. Compare the copy with the handed-out "
        "lab, and take differences in code the participant was meant to write for their work",
        version=update.version,
        restart=" (tests or helper files changed too: they have to restart Python first)"
        if update.restart
        else "",
    )
