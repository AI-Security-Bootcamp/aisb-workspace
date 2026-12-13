// Carrying typing that has not reached the server yet over onto someone else's
// edit of the same cell, so that it is kept rather than replaced. The server
// does the same for edits that cross on the way (core/merge.py); both use
// diff-match-patch with the same settings.

import DiffMatchPatch from "diff-match-patch";

const engine = new DiffMatchPatch();
// Exact, not fuzzy: by default a change is also placed where the text around it only looks
// alike, and text is deleted that differs from what the edit deleted. That suits prose; in
// code it would change the wrong line, so such a change counts as a conflict instead. The
// match score adds mismatches to how far the text moved: a tiny threshold with a huge
// distance lets text move (lines inserted above) but not differ.
engine.Match_Threshold = 0.001;
engine.Match_Distance = 1_000_000_000;
engine.Patch_DeleteThreshold = 0;

/**
 * `mine` (an edit of `base`) carried over onto `theirs` (another edit of `base`);
 * null where both changed the same text.
 */
export function rebase(base: string, mine: string, theirs: string): string | null {
  if (mine === base) return theirs;
  if (theirs === base) return mine;
  const [merged, applied] = engine.patch_apply(engine.patch_make(base, mine), theirs);
  return applied.every(Boolean) ? merged : null;
}
