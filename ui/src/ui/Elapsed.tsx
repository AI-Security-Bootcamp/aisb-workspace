import { useEffect, useState } from "react";

/** Seconds since `since` (ms since the epoch), ticking: "12s", then "3m 05s". */
export function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);
  return <>{formatDuration(Math.max(0, Math.round((now - since) / 1000)))}</>;
}

/** A number of seconds as "12s" or "3m 05s". */
export function formatDuration(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  return `${Math.floor(seconds / 60)}m ${String(seconds % 60).padStart(2, "0")}s`;
}
