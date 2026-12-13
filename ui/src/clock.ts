// The server times things by its own clock (when a run started), and this
// browser's clock may be set differently. Comparing the two once is enough to
// show "running 2m 05s" correctly after a reload.

/** The comparison is good to about a second, so a smaller difference counts as none. */
const TOLERANCE_MS = 2000;

/**
 * How far this browser's clock is ahead of the server's, in ms, from a request
 * sent at `asked` and answered at `answered` (browser clock) whose response
 * carried the HTTP `Date` header `dateHeader`. Null if the header says nothing.
 */
export function clockSkew(asked: number, answered: number, dateHeader: string | null): number | null {
  const serverTime = Date.parse(dateHeader ?? "");
  if (Number.isNaN(serverTime)) return null;
  // The header leaves out the fraction of the second: on average the server was half a second further on.
  const skew = (asked + answered) / 2 - (serverTime + 500);
  return Math.abs(skew) < TOLERANCE_MS ? 0 : skew;
}
