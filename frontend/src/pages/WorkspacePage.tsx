import "../styles/workspacePage.css";
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DecisionPanel } from "../components/DecisionPanel";
import { PinnedAsk } from "../components/PinnedAsk";
import { RdLabOverview } from "../components/RdLabOverview";
import { WorkspaceHead } from "../components/WorkspaceHead";
import { useRuns } from "../lib/hubData";
import { WORKSPACES, stepHref, type Process, type WorkspaceId } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { canResumeRun, dayMonth, runTypeLabel } from "../lib/runs";
import { useResume } from "../lib/useResume";
import { cardView, stepState, type Activity as StepActivity } from "../lib/workspaceCard";
import { headPill, itemsOf, kindPills, oldestFirst, percentDone, workspaceActivity, workspaceKpis, type Kpi, type KpiId } from "../lib/workspacePage";
import type { ReviewItem, RunManifest, StewardshipFlow, TurnContext } from "../types";
import { RunProcess, stepView, useActivity, useHouseFlow, writeWalk } from "./ProcessHub";

// A workspace's page (spec app-layout-linear, slice 4): its head, four pills, one band per process and, beside them, what needs you.

/** The agent turn router's name for each workspace (spec agent-panel D2). */
const TURN_WORKSPACE: Record<WorkspaceId, TurnContext["workspace"]> = {
  stewardiq: "stewardiq", argus: "argus", transitionIntel: "transition", rdLab: "rd_lab", dataHub: "data_hub",
};

/** The head's two buttons, by workspace: the way to start work and the way to the main screen. */
const HEAD_BUTTONS: Record<WorkspaceId, [primary: [string, string], ghost: [string, string]]> = {
  rdLab: [["New theme →", "#/theme"], ["Open Theme Radar", "#/emergingThemes"]],
  stewardiq: [["New engagement →", "#/stewardship"], ["Open Triage Inbox", "#/triage"]],
  transitionIntel: [["Run monitoring →", "#/portfolio-monitoring"], ["Open Scorecard", "#/transition"]],
  dataHub: [["Load feed →", "#/feeds"], ["Open Security Master", "#/securityMaster"]],
  argus: [["New extraction run", "#/argus/new"], ["Open Research Desk", "#/argus/desk"]],
};

const ASK_SUGGESTIONS = ["Which runs failed?", "Which outputs has nothing used yet?", "Which issues are open?"];

export function WorkspacePage({ id, canAsk }: { id: WorkspaceId; canAsk: boolean }) {
  const w = WORKSPACES.find((x) => x.id === id)!;
  const { runs, error, retry } = useRuns();
  const { flow, error: flowError } = useHouseFlow();
  const activity = useActivity();
  const itemsQuery = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) });
  const allItems = itemsQuery.data ?? [];
  const items = oldestFirst(itemsOf(w, allItems), runs ?? []);
  const [pressed, setPressed] = useState<KpiId>("needs");
  const [asking, setAsking] = useState(false);

  const stepsRunning = w.processes.flatMap((p) => p.steps).filter((s) => !s.planned && runs && stepState(s, runs, flow, activity) === "now").length;
  const kpis = runs ? workspaceKpis(w, runs, allItems, new Date()) : null;
  const activityNow = runs ? workspaceActivity(w, runs) : null;
  // The drawing lights up as the workspace's start-page card did: waiting on a person, running, or not at all.
  const tone = cardView(w, runs, flow, new Date(), activity).status.tone;
  const accent = tone === "wait" || tone === "now" ? tone : null;
  const [primary, ghost] = HEAD_BUTTONS[id];

  return (
    <div className="page wsp">
      <WorkspaceHead id={id} pill={itemsQuery.data ? headPill(items.length, stepsRunning) : undefined} accent={accent} known={runs !== null && (flow !== null || flowError !== null)}>
        <a className="wsp-btn" href={primary[1]}>{primary[0]}</a>
        <a className="wsp-btn wsp-ghost" href={ghost[1]}>{ghost[0]}</a>
        {canAsk && (
          <button type="button" className="wsp-btn wsp-ghost" aria-expanded={asking} aria-controls="wsp-ask" onClick={() => setAsking(!asking)}>
            Ask about {w.short ?? w.name}
          </button>
        )}
      </WorkspaceHead>
      {canAsk && asking && <AskPopover id={id} about={w.short ?? w.name} onClose={() => setAsking(false)} />}

      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. Step states are unknown until the backend responds.{" "}
          <button type="button" className="link-button" onClick={retry}>Retry</button>
        </p>
      )}
      {id === "stewardiq" && flowError && <p className="error-text" role="alert">The stewardship flow could not be loaded: {flowError}. Stage numbers are unknown.</p>}

      {id === "rdLab" && <RdLabOverview link={false} />}

      <div className="wsp-pills" role="group" aria-label={`${w.name} at a glance`}>
        {(kpis ?? []).map((k) => (
          <button key={k.id} type="button" className="wsp-pill" aria-pressed={pressed === k.id} onClick={() => setPressed(k.id)}>
            {k.label} <span>{k.value}</span>
          </button>
        ))}
      </div>
      {kpis && <KpiBox kpi={kpis.find((k) => k.id === pressed)!} />}

      <div className="wsp-grid">
        <div className="wsp-bands">
          {w.processes.map((p) => (
            <Band key={p.id} p={p} runs={runs} flow={flow} activity={activity} />
          ))}
        </div>
        <aside className="wsp-side" aria-label={`Needs you in ${w.name}`}>
          <NeedsYou name={w.name} items={items} loaded={itemsQuery.isSuccess} />
          {activityNow && <Activity {...activityNow} onResumed={retry} />}
        </aside>
      </div>
    </div>
  );
}

/** Ask ARP under the head, for a person who may ask; Escape closes it. */
function AskPopover({ id, about, onClose }: { id: WorkspaceId; about: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="wsp-ask-wrap">
      <div id="wsp-ask" className="wsp-ask">
        <PinnedAsk about={about} canAsk suggestions={ASK_SUGGESTIONS} context={{ workspace: TURN_WORKSPACE[id] }} />
      </div>
    </div>
  );
}

/** The pressed pill's box: its title and number, its first three rows and the way to all of them. */
function KpiBox({ kpi }: { kpi: Kpi }) {
  return (
    <section className="wsp-box" aria-label={kpi.label}>
      <div className="wsp-box-head">
        <h2>
          {kpi.label} <span>{kpi.value}</span>
        </h2>
        <a href={kpi.all}>All →</a>
      </div>
      {kpi.rows.length === 0 ? (
        <p className="muted">Nothing here yet.</p>
      ) : (
        <ul>
          {kpi.rows.map((r) => (
            <li key={r.key}>
              <a href={r.href}>
                <span>{r.title}</span>
                <span className="wsp-note">{r.note}</span>
              </a>
            </li>
          ))}
        </ul>
      )}
      <p className="wsp-count">Showing {Math.min(3, kpi.total)} of {kpi.total}</p>
    </section>
  );
}

/** One process: its title, cadence, Run button and "done when", then a card per step. */
function Band({ p, runs, flow, activity }: { p: Process; runs: RunManifest[] | null; flow: StewardshipFlow | null; activity: StepActivity | null }) {
  return (
    <section className="wsp-band" aria-labelledby={`band-${p.id}`}>
      <div className="wsp-band-head">
        <h2 id={`band-${p.id}`}>{p.title}</h2>
        <span className="chip">{p.cadence}</span>
        {p.run && <RunProcess p={p} compact />}
      </div>
      <p className="wsp-done"><strong>Done when</strong> {p.outcome}</p>
      <ol className="wsp-steps">
        {p.steps.map((s, i) => {
          const view = stepView(s, runs, flow, activity);
          const inner = (
            <>
              <span className="wsp-step-top">
                <span className="wsp-step-num">{i + 1}</span>
                {s.planned ? <span className="wsp-step-line">Planned</span> : <span className={`wsp-step-line wsp-${view.line.tone}`}>{view.line.text}</span>}
              </span>
              <span className="wsp-step-title">{s.label}</span>
              <span className="wsp-step-does">{s.does}</span>
            </>
          );
          return (
            <li key={`${s.tab}-${s.sub ?? ""}-${i}`}>
              {s.planned ? (
                <div className="wsp-step wsp-planned">{inner}</div>
              ) : (
                <a className={`wsp-step wsp-step-${view.line.tone}`} href={stepHref(s)} onClick={() => writeWalk({ id: p.id, step: i })}>
                  {inner}
                </a>
              )}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

/** What waits on a person in this workspace: pills per kind, then a decision panel for the first three. */
function NeedsYou({ name, items, loaded }: { name: string; items: ReviewItem[]; loaded: boolean }) {
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<ReviewItem["kind"] | null>(null);
  const pills = kindPills(items);
  const shown = kind === null ? items : items.filter((i) => i.kind === kind);
  const decided = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
    void queryClient.invalidateQueries({ queryKey: queryKeys.waiting });
  };
  // A kind whose last item was decided leaves the filter on All.
  useEffect(() => {
    if (kind !== null && !items.some((i) => i.kind === kind)) setKind(null);
  }, [kind, items]);
  return (
    <section className="wsp-needs">
      <h2>
        Needs you <span>in {name}</span>
      </h2>
      {pills.length > 1 && (
        <div className="wsp-kinds" role="group" aria-label="Item kinds">
          {pills.map((k) => (
            <button key={k.label} type="button" className="wsp-pill wsp-pill-small" aria-pressed={kind === k.kind} onClick={() => setKind(k.kind)}>
              {k.label} <span>{k.count}</span>
            </button>
          ))}
        </div>
      )}
      {loaded && shown.length === 0 && <p className="muted">Nothing waits on you here.</p>}
      {shown.slice(0, 3).map((i) => (
        <DecisionPanel key={`${i.run_id}/${i.item_key}`} item={i} onDecided={decided} />
      ))}
      {shown.length > 0 && <p className="wsp-count">Showing {Math.min(3, shown.length)} of {shown.length}</p>}
    </section>
  );
}

/** Running runs with a bar, failed runs with Resume, and the newest run that finished. */
function Activity({ running, failed, finished, onResumed }: ReturnType<typeof workspaceActivity> & { onResumed: () => void }) {
  const { busyId, error, resume } = useResume();
  return (
    <section className="wsp-activity">
      <h2>Activity</h2>
      {running.length + failed.length === 0 && !finished && <p className="muted">No runs yet.</p>}
      <ul>
        {running.map((r) => {
          const p = percentDone(r);
          return (
            <li key={r.run_id} className="wsp-run">
              <span className="wsp-run-line">
                <span>{runTypeLabel(r.run_type)}</span>
                {p !== null && <span>{p} %</span>}
              </span>
              <span className="wsp-bar"><i style={{ width: `${p ?? 0}%` }} /></span>
            </li>
          );
        })}
        {failed.slice(0, 3).map((r) => (
          <li key={r.run_id} className="wsp-failed">
            <span>{runTypeLabel(r.run_type)} failed · {dayMonth(r.created_at)}</span>
            {canResumeRun(r.run_type, r.status) && <button type="button" className="secondary" disabled={busyId !== null} onClick={() => void resume(r.run_id, onResumed)}>Resume</button>}
          </li>
        ))}
        {finished && (
          <li className="wsp-finished">
            <span>{runTypeLabel(finished.run_type)} finished</span>
            <span className="wsp-note">{dayMonth(finished.created_at)}</span>
          </li>
        )}
      </ul>
      {error && <p className="error-text" role="alert">{error.message}</p>}
    </section>
  );
}
