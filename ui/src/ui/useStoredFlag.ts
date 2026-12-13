import { useCallback, useState } from "react";

/**
 * A yes/no choice that this browser remembers between visits. `initial` decides
 * the first time, or when the browser will not store anything.
 */
export function useStoredFlag(key: string, initial: () => boolean): [boolean, (value: boolean) => void] {
  const [flag, setFlag] = useState(() => {
    try {
      const stored = window.localStorage.getItem(key);
      return stored === null ? initial() : stored === "true";
    } catch {
      return initial();
    }
  });

  const store = useCallback(
    (value: boolean) => {
      setFlag(value);
      try {
        window.localStorage.setItem(key, String(value));
      } catch {
        // Storage is unavailable (private browsing, a full disk): the choice lasts for this visit.
      }
    },
    [key],
  );

  return [flag, store];
}
