import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { RunManifest } from "../types";
import { ACTIVE_STATUSES } from "./runs";
import { listAllRuns, usePoll } from "./poll";
import { useToken } from "./reviewer";

// The two live counts the start page, the top bar and the landing page read.

/** Runs, refreshed every 3 s while one is live, every 15 s otherwise. Null
 * until the first answer: a count nobody received is unknown, never zero. */
export function useRuns() {
  const [runs, setRuns] = useState<RunManifest[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      setRuns(await listAllRuns());
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, []);
  usePoll(load, runs?.some((r) => ACTIVE_STATUSES.has(r.status)) ? 3000 : 15000);
  // Signing in (or switching user) answers a 401 at once instead of waiting for Retry.
  const [token] = useToken();
  const lastToken = useRef(token);
  useEffect(() => {
    if (lastToken.current !== token) {
      lastToken.current = token;
      void load();
    }
  }, [token, load]);
  return { runs, error, retry: load };
}

/** `GET /api/waiting`'s total, loaded once; null until it answers or when it fails. */
export function useWaitingTotal() {
  const [total, setTotal] = useState<number | null>(null);
  useEffect(() => {
    api.getWaiting().then((w) => setTotal(w.total), () => setTotal(null));
  }, []);
  return total;
}
