import { useSyncExternalStore } from "react";

const NARROW = "(max-width: 760px)";

/** True while the viewport matches `query` (default: a phone-width screen, where the trace is a list instead of columns). */
export function useNarrow(query: string = NARROW): boolean {
  return useSyncExternalStore(
    (notify) => {
      const media = window.matchMedia(query);
      media.addEventListener("change", notify);
      return () => media.removeEventListener("change", notify);
    },
    () => window.matchMedia(query).matches,
  );
}
