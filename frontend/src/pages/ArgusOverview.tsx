import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DecisionPanel } from "../components/DecisionPanel";
import { PinnedAsk } from "../components/PinnedAsk";
import { WorkspaceHead } from "../components/WorkspaceHead";
import {
  GROUPS, headPill, oldestItem, overviewRows, visibleRows,
  type GroupId, type ListedRun, type OverviewRow, type Schedule,
} from "../lib/argusOverview";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { errorDetail } from "../lib/barrier";
import { useRuns } from "../lib/hubData";
import { PROMISES } from "../lib/landing";
import { usePoll } from "../lib/poll";
import { queryKeys } from "../lib/queryClient";
import { useMe } from "../lib/reviewer";
import "../styles/argusOverview.css";
import type { ArgusDraft } from "../types";

// Questions Ask ARP's tools can answer today (issues, outputs and portfolio data); it cannot see review state or steps.
const ASK_SUGGESTIONS = ["Which extracted values are blocked by a data check?", "Which Argus runs failed?", "Which outputs have not been used yet?"];

/** Every page of `GET /api/argus/runs`: each answer names the cursor of the next. */
async function listEveryRun(): Promise<ListedRun[]> {
  const runs: ListedRun[] = [];
  for (let cursor: number | null = 0; cursor !== null; ) {
    const page: Awaited<ReturnType<typeof api.listArgusRuns>> = await api.listArgusRuns(cursor);
    runs.push(...page.runs);
    cursor = page.next_cursor;
  }
  return runs;
}

/** `#/argus`: what runs, what waits for a person and what is planned, with the oldest open value beside it. */
export function ArgusOverview() {
  const queryClient = useQueryClient();
  const me = useMe();
  const { runs: manifests } = useRuns();
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) });
  const [runs, setRuns] = useState<ListedRun[] | null>(null);
  const [flows, setFlows] = useState<ArgusDraft[]>([]);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [plannedError, setPlannedError] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [group, setGroup] = useState<GroupId | null>(null);
  const [filter, setFilter] = useState("");
  const [chatOpen, setChatOpen] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  const resuming = useRef(false);

  const load = useCallback(async () => {
    try {
      const [r, f] = await Promise.all([listEveryRun(), api.listArgusFlows()]);
      setRuns(r);
      setFlows(f.flows);
      setError(null);
    } catch (err) {
      setError(errorDetail(err as Error));
    }
    api.listArgusSchedules().then((s) => (setSchedules(s), setPlannedError(false)), () => setPlannedError(true));
  }, []);
  const active = runs?.some((r) => r.status === "running" || r.status === "open" || r.status === "pending");
  usePoll(load, active ? 3000 : 15000);

  // Ctrl F (or Cmd F) goes to the Filter box instead of the browser's find bar.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        search.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const rows = runs === null ? [] : overviewRows(runs, flows, schedules);
  const shown = visibleRows(rows, group, filter);
  const argusRuns = (manifests ?? []).filter((r) => ARGUS_RUN_TYPES.includes(r.run_type));
  const needYou = (items.data ?? []).filter((i) => ARGUS_RUN_TYPES.includes(i.run_type)).length;
  const pill = manifests === null ? null : headPill(
    argusRuns.filter((r) => r.status === "running" || r.status === "pending").length, needYou,
    argusRuns.filter((r) => ["failed", "cancelled", "partially_completed"].includes(r.status)).length,
  );
  const oldest = oldestItem(items.data ?? [], ARGUS_RUN_TYPES, new Map((manifests ?? []).map((r) => [r.run_id, r.created_at])));
  const canAsk = me !== null && me.role !== "viewer";

  async function resume(runIds: string[]) {
    if (resuming.current) return;
    resuming.current = true;
    setActionError(null);
    try {
      for (const id of runIds) await api.resumeRun(id);
      await load();
    } catch (err) {
      setActionError(errorDetail(err as Error));
    } finally {
      resuming.current = false;
    }
  }

  return (
    <div className="ov">
      <WorkspaceHead id="argus" pill={pill} accent={needYou > 0 ? "wait" : null} known={manifests !== null}>
        <a className="button-link" href="#/argus/new">New extraction run →</a>
        <a className="button-link secondary" href="#/argus/desk">Open Research Desk</a>
      </WorkspaceHead>
      {error && <p className="error-text" role="alert">Runs could not be loaded: {error}.</p>}
      {actionError && <p className="error-text" role="alert">The run could not be resumed: {actionError}.</p>}
      <div className="ov-grid">
        <section className="ov-list" aria-label="Runs">
          <div className="ov-tools">
            <div role="group" aria-label="Show" className="ov-pills">
              <button type="button" aria-pressed={group === null} onClick={() => setGroup(null)}>All runs <span>{rows.length}</span></button>
              {GROUPS.map((g) => (
                <button key={g.id} type="button" aria-pressed={group === g.id} onClick={() => setGroup(group === g.id ? null : g.id)}>
                  {g.pill} <span>{rows.filter((r) => r.group === g.id).length}</span>
                </button>
              ))}
            </div>
            <label className="ov-filter">
              <input ref={search} type="search" value={filter} placeholder="Filter" aria-label="Filter runs" onChange={(e) => setFilter(e.target.value)} />
              <kbd aria-hidden="true">Ctrl F</kbd>
            </label>
          </div>
          <div className="ov-box" tabIndex={-1}>
            {runs === null && !error && <p className="ov-empty" role="status">Loading runs…</p>}
            {runs !== null && shown.length === 0 && (
              <p className="ov-empty">{rows.length === 0 ? "No runs yet. Start one with New extraction run." : "No run matches."}</p>
            )}
            {GROUPS.map((g) => {
              const inGroup = shown.filter((r) => r.group === g.id);
              return inGroup.length === 0 ? null : (
                <section key={g.id} className="ov-group" aria-label={g.title}>
                  <h2>{g.title} <span>{inGroup.length}</span></h2>
                  <ul>{inGroup.map((r) => <Row key={r.key} row={r} onResume={resume} />)}</ul>
                </section>
              );
            })}
          </div>
          {plannedError && <p className="ov-note" role="status">Scheduled runs could not be loaded.</p>}
        </section>
        <div className="ov-side" onKeyDown={(e) => e.key === "Escape" && setChatOpen(false)}>
          {oldest ? (
            <DecisionPanel key={`${oldest.run_id}/${oldest.item_key}`} item={oldest} onDecided={() => void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems })} />
          ) : (
            <p className="ov-nothing">{items.isSuccess ? "Nothing waits for you." : "Loading what waits for you…"}</p>
          )}
          <button type="button" className="secondary ov-chat-open" aria-expanded={chatOpen} onClick={() => setChatOpen(!chatOpen)}>Chat with documents</button>
          <div className={`ov-chat${chatOpen ? " ov-chat-shown" : ""}`}>
            <PinnedAsk about="Argus" canAsk={canAsk} suggestions={ASK_SUGGESTIONS} context={{ workspace: "argus" }} />
          </div>
        </div>
      </div>
      <ul className="ov-strip" aria-label="How Argus works">
        {PROMISES.map(([n, title, line]) => (
          <li key={n}><b>{n}</b><span>{title}</span><small>{line}</small></li>
        ))}
      </ul>
    </div>
  );
}

function Row({ row, onResume }: { row: OverviewRow; onResume: (runIds: string[]) => void }) {
  const a = row.action;
  const { percent } = row;
  return (
    <li className={`ov-row${row.running ? " ov-running" : ""}`}>
      <span className="ov-id mono">{row.id}</span>
      <span className="ov-line">{row.line}</span>
      <span className="ov-pct mono">
        {percent !== null && (
          <>
            <span className="mon-bar" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < Math.floor(percent / 10) ? "on" : undefined} />)}</span>
            {percent}%
          </>
        )}
      </span>
      <span className="ov-act">
        {a.kind === "resume" && <button type="button" className="secondary" onClick={() => onResume(a.runIds)}>Resume</button>}
        {a.kind === "review" && <a href={a.href}>{a.count} to review</a>}
        {a.kind === "setup" && <a href={a.href}>Continue setup</a>}
        {a.kind === "date" && <span className="mono">{a.text}</span>}
      </span>
    </li>
  );
}
