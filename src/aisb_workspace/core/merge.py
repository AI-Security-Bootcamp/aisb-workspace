"""Carrying one edit over onto text that someone else changed in the meantime.

Two people typing in one cell each send the whole cell, made from the text
they last had. Without merging, the later edit replaces the earlier. With
it, the later edit's change is applied to the current text, so both survive.
This is what diff-match-patch (Google's library, used in Google Docs for the
same purpose) is for: it locates each change by its surrounding text.
"""

from diff_match_patch import diff_match_patch

_engine = diff_match_patch()
# Exact, not fuzzy: by default a change is also placed where the text around it only looks
# alike, and text is deleted that differs from what the edit deleted. That suits prose; in
# code it would change the wrong line, so such a change is reported as a conflict instead.
# The match score adds mismatches (one is at least 1/32) to how far the text moved (here
# almost nothing): a tiny threshold lets text move, as when the other edit inserted lines
# above, but not differ.
_engine.Match_Threshold = 0.001
_engine.Match_Distance = 1_000_000_000
_engine.Patch_DeleteThreshold = 0.0


def rebase(base: str, mine: str, theirs: str) -> str | None:
    """`mine` (an edit of `base`) carried over onto `theirs` (another edit of `base`).

    None if some of the change cannot be placed, because both edits changed
    the same text: the caller decides which one wins then.
    """
    if mine == base or theirs == base:
        return theirs if mine == base else mine
    patches = _engine.patch_make(base, mine)
    merged, applied = _engine.patch_apply(patches, theirs)
    return merged if all(applied) else None
