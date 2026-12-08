import { useEffect, useMemo, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { label } from "../lib/argusStart";
import { POLL_MS, useArgusRun } from "../lib/useArgusRun";
import { STAGES, STAGE_LABEL, actionEntry, firstStageWithCalls, secondsText, inspectorEvents, isActive, timeText, tokenText, type CallSummary, type Stage } from "../lib/runTrace";
import type { RunManifest } from "../types";

type Tab = "inputs" | Stage | "issues";
type View = "summary" | "answer" | "json";
const VIEWS: [View, string][] = [["summary", "Summary"], ["answer", "Full answer"], ["json", "JSON"]];

/** `#/argus/inspector[/<run_id>[/<company_id>/<field_id>]]`: every model call behind one value, by stage. */
export function ArgusInspector({ runId, companyId, fieldId }: { runId: string | null; companyId: string | null; fieldId: string | null }) {
  const { run, loaded } = useArgusRun(runId, "inspector");
  if (!runId || !run) {
    return (
      <section className="scr">
        <ScreenHead screen="Inspector" crumbs={runId ? <span className="mono">{runId}</span> : "No runs"} />
        {loaded && !runId && <p className="scr-empty">No extraction runs yet <a href="#/argus/new">New extraction</a></p>}
        {loaded && runId && <p className="scr-empty" role="alert">This run was not found. <a href="#/argus/new">New extraction</a></p>}
      </section>
    );
  }
  return <InspectorRun run={run} companyId={companyId} fieldId={fieldId} />;
}

function InspectorRun({ run, companyId, fieldId }: { run: RunManifest; companyId: string | null; fieldId: string | null }) {
  const navigate = useNavigate();
  const every = isActive(run) ? POLL_MS : false;
  const progress = useQuery({ queryKey: ["run", run.run_id, "progress"], queryFn: () => api.getRunProgress(run.run_id), refetchInterval: every });
  const attempts = useQuery({ queryKey: ["run", run.run_id, "attempts"], queryFn: () => api.getRunAttempts(run.run_id), refetchInterval: every });
  const all = useQuery({ queryKey: ["run", run.run_id, "calls"], queryFn: () => api.getRunCalls(run.run_id), refetchInterval: every });

  // Without a field: the first call with an error, else the first call (of the chosen company, if any).
  const first = useMemo(() => {
    const valueCalls = (all.data ?? []).filter((c) => c.field_id && (!companyId || c.company_id === companyId));
    return valueCalls.find((c) => c.error) ?? valueCalls[0];
  }, [all.data, companyId]);
  useEffect(() => {
    if (!fieldId && first) navigate(`/argus/inspector/${encodeURIComponent(run.run_id)}/${encodeURIComponent(first.company_id)}/${encodeURIComponent(first.field_id!)}`, { replace: true });
  }, [fieldId, first, navigate, run.run_id]);

  const stageQueries = useQueries({
    queries: STAGES.map((stage) => ({
      queryKey: ["run", run.run_id, "calls", companyId, fieldId, stage],
      queryFn: () => api.getRunCalls(run.run_id, { company_id: companyId!, field_id: fieldId!, stage }),
      enabled: !!companyId && !!fieldId,
      refetchInterval: every,
    })),
  });
  const byStage = Object.fromEntries(STAGES.map((s, i) => [s, stageQueries[i].data ?? []])) as Record<Stage, CallSummary[]>;
  const counts = Object.fromEntries(STAGES.map((s) => [s, byStage[s].length])) as Record<Stage, number>;
  const calls = STAGES.flatMap((s) => byStage[s]).sort((a, b) => (a.created_at < b.created_at ? -1 : 1));
  const issues = calls.filter((c) => c.error);
  const loadedStages = stageQueries.every((q) => q.isSuccess);

  const [picked, setPicked] = useState<Tab | null>(null);
  const [view, setView] = useState<View>("summary");
  const tab: Tab = picked ?? firstStageWithCalls(counts);
  const shown = tab === "inputs" ? [] : tab === "issues" ? issues : byStage[tab];
  const newest = shown[shown.length - 1];
  const company = progress.data?.companies.find((c) => c.company_id === companyId)?.name ?? companyId;
  const attemptList = attempts.data ?? [];
  const events = inspectorEvents(calls, attemptList);
  const review = `#/argus/review/${encodeURIComponent(run.run_id)}`;

  const companies = progress.data?.companies ?? [];
  const fields = useMemo(() => [...new Set((all.data ?? []).filter((c) => c.company_id === companyId && c.field_id).map((c) => c.field_id!))], [all.data, companyId]);
  const go = (c: string, f: string | null) => navigate(`/argus/inspector/${encodeURIComponent(run.run_id)}/${encodeURIComponent(c)}${f ? `/${encodeURIComponent(f)}` : ""}`);

  return (
    <section className="scr">
      <ScreenHead screen="Inspector" crumbs={<><span className="mono scr-run">{run.run_id}</span> <span className="scr-sep">/</span> {companyId ? (fieldId ? `${company} · ${fieldId}` : company) : label(run)}</>}>
        <a className="button-link secondary" href={`#/argus/monitor/${encodeURIComponent(run.run_id)}`}>Run overview</a>
        <a className="button-link secondary" href={review}>Open in review</a>
      </ScreenHead>
      <div className="ins-pick">
        <label>Company <select value={companyId ?? ""} onChange={(e) => go(e.target.value, null)}>
          {!companyId && <option value="">–</option>}
          {companies.map((c) => <option key={c.company_id} value={c.company_id}>{c.name}</option>)}
        </select></label>
        <label>Field <select value={fieldId ?? ""} onChange={(e) => companyId && go(companyId, e.target.value)}>
          {!fieldId && <option value="">–</option>}
          {fields.map((f) => <option key={f} value={f}>{f}</option>)}
        </select></label>
      </div>
      <div className="ins-tabs" role="tablist" aria-label="Stages">
        {(["inputs", ...STAGES, "issues"] as Tab[]).map((t) => {
          const n = t === "inputs" ? null : t === "issues" ? issues.length : counts[t];
          return (
            <button key={t} type="button" role="tab" aria-selected={t === tab} className={`ins-tab${t === tab ? " on" : ""}${t === "issues" && n ? " bad" : ""}`} onClick={() => { setPicked(t); setView("summary"); }}>
              {t === "inputs" ? "Inputs" : t === "issues" ? "Issues" : STAGE_LABEL[t]}{n !== null && <>{" "}<span>{n}</span></>}
            </button>
          );
        })}
      </div>
      <div className="ins-body">
        <div className="ins-main">
          {tab === "inputs" ? <Inputs runId={run.run_id} /> : (
            <>
              <CallStrip call={newest} />
              <div className="ins-views">
                {VIEWS.map(([v, text]) => <button key={v} type="button" className="ins-pill" aria-pressed={view === v} onClick={() => setView(v)}>{text}</button>)}
                {newest && tab !== "issues" && <span className="ins-attempt">{STAGE_LABEL[tab]} · attempt {newest.attempt_no} of {attemptList.length || newest.attempt_no}</span>}
              </div>
              {view === "summary" ? <ActionLog calls={calls} empty={loadedStages && !!companyId} /> : <CallBody call={newest} json={view === "json"} />}
            </>
          )}
        </div>
        <aside className="ins-events" aria-label="Events">
          <h2>Events <span>{events.length}</span></h2>
          <ol>
            {events.map((e, i) => <li key={i} className={e.failed ? "bad" : ""}><time>{timeText(e.at)}</time><i aria-hidden="true" />{e.text}</li>)}
          </ol>
        </aside>
      </div>
    </section>
  );
}

function CallStrip({ call }: { call: CallSummary | undefined }) {
  const cache = call && call.input_tokens ? `${Math.round((100 * call.cache_read_tokens) / call.input_tokens)}%` : "–";
  const cells: [string, string][] = call
    ? [["time", secondsText(call.seconds)], ["model", call.model],
      ["tokens", `${tokenText(call.input_tokens)} in · ${tokenText(call.output_tokens)} out`], ["cost", call.cost_usd === null ? "–" : `$${call.cost_usd.toFixed(2)}`], ["cache", cache]]
    : [["time", "–"], ["model", "–"], ["tokens", "–"], ["cost", "–"], ["cache", "–"]];
  return (
    <dl className="ins-strip">
      {cells.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
    </dl>
  );
}

function ActionLog({ calls, empty }: { calls: CallSummary[]; empty: boolean }) {
  return (
    <div className="ins-log">
      <h2>Action log <span>What happened to this value, step by step.</span></h2>
      {calls.length === 0 && empty && <p className="scr-empty">No model calls for this value.</p>}
      <ol>
        {calls.map((c) => {
          const e = actionEntry(c);
          return (
            <li key={c.call_id} className={e.failed ? "bad" : ""}>
              <i aria-hidden="true" />
              <p><b>{e.title}</b> <span className="mono">{c.stage.toUpperCase()}</span><time>{timeText(c.created_at)}</time></p>
              <p className="ins-line">{e.line}</p>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function CallBody({ call, json }: { call: CallSummary | undefined; json: boolean }) {
  const detail = useQuery({ queryKey: ["model-call", call?.call_id], queryFn: () => api.getModelCall(call!.call_id), enabled: !!call });
  if (!call) return <p className="scr-empty">No call to show.</p>;
  if (detail.isError) return <p className="decision-error" role="alert">Could not load this call.</p>;
  const d = detail.data;
  if (!d) return <p className="scr-empty" role="status">Loading…</p>;
  if (d.redacted) return <p className="ins-hidden">Hidden for your role</p>;
  if (json) return <pre className="ins-pre">{JSON.stringify(d, null, 2)}</pre>;
  return (
    <div className="ins-answer">
      {d.system && <><h3>System</h3><pre className="ins-pre">{d.system}</pre></>}
      <h3>Prompt</h3>
      <pre className="ins-pre">{d.prompt}</pre>
      <h3>Answer</h3>
      <pre className="ins-pre">{typeof d.answer === "string" ? d.answer : JSON.stringify(d.answer, null, 2)}</pre>
    </div>
  );
}

function Inputs({ runId }: { runId: string }) {
  const flows = useQuery({ queryKey: ["argus", "flows"], queryFn: () => api.listArgusFlows() });
  const flowId = flows.data?.flows.find((f) => f.run_id === runId)?.flow_id;
  const flow = useQuery({ queryKey: ["argus", "flow", flowId], queryFn: () => api.getArgusFlow(flowId!), enabled: !!flowId });
  if (flows.isSuccess && !flowId) return <p className="scr-empty">This run did not start from a flow, so its inputs are not listed.</p>;
  const f = flow.data;
  if (!f) return <p className="scr-empty" role="status">Loading…</p>;
  return (
    <div className="ins-inputs">
      <h2>Companies <span>{f.companies.length}</span></h2>
      <ul>{f.companies.map((c) => <li key={c.company_id}>{c.name}</li>)}</ul>
      <h2>Documents <span>{f.files.length}</span></h2>
      <ul>{f.files.map((d) => <li key={d.key}>{d.company_name} · {d.filename}{d.year ? ` · ${d.year}` : ""}</li>)}</ul>
    </div>
  );
}
