import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { listAllRuns } from "./poll";
import { isActive, pickRun } from "./runTrace";
import type { RunManifest } from "../types";

export const POLL_MS = 3000;

/** The Argus run a screen shows: the one in the address, else `pickRun` (and the address is replaced with it).
 * The run is the entry of the run list, which refreshes every 3 seconds while a run is open and active. */
export function useArgusRun(runId: string | null, screen: "monitor" | "inspector") {
  const navigate = useNavigate();
  const list = useQuery({
    queryKey: ["runs", "all"],
    queryFn: listAllRuns,
    refetchInterval: (q) => (q.state.data?.some((r) => r.run_id === runId && isActive(r)) ? POLL_MS : false),
  });
  const runs: RunManifest[] = list.data ?? [];
  const picked = runId ? null : pickRun(runs);
  useEffect(() => {
    if (picked) navigate(`/argus/${screen}/${encodeURIComponent(picked.run_id)}`, { replace: true });
  }, [picked, navigate, screen]);
  const run = runId ? runs.find((r) => r.run_id === runId) : undefined;
  return { run, runs, loaded: list.isSuccess, failed: list.isError, refetch: list.refetch };
}
