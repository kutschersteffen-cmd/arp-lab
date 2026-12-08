import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ScreenHead } from "../components/argus/ScreenHead";
import { label } from "../lib/argusStart";
import { activatable } from "../lib/activatable";
import { POLL_MS, useArgusRun } from "../lib/useArgusRun";
import {
  GLYPH, STAGES, STAGE_LABEL, STATUS_WORD, clock, companyStatus, isActive, runPercent, stageLine, tokenText,
  type CompanyProgress, type Stage,
} from "../lib/runTrace";
import type { ReviewItem, RunManifest } from "../types";

const dateNow = () => Date.now();

/** `#/argus/monitor[/<run_id>]`: one extraction run, per company and stage, while it works. */
export function ArgusMonitor({ runId }: { runId: string | null }) {
  const { run, loaded, refetch } = useArgusRun(runId, "monitor");

  if (!runId) {
    return loaded && !run ? (
      <section className="scr">
        <ScreenHead screen="Monitor" crumbs="No runs" />
        <p className="scr-empty">No extraction runs yet <a href="#/argus/new">New extraction</a></p>
      </section>
    ) : <section className="scr"><ScreenHead screen="Monitor" crumbs="…" /></section>;
  }
  if (!run) {
    return (
      <section className="scr">
        <ScreenHead screen="Monitor" crumbs={<span className="mono">{runId}</span>} />
        {loaded && <p className="scr-empty" role="alert">This run was not found. <a href="#/argus/new">New extraction</a></p>}
      </section>
    );
  }
  return <MonitorRun run={run} refetchRun={refetch} />;
}

function MonitorRun({ run, refetchRun }: { run: RunManifest; refetchRun: () => Promise<unknown> }) {
  const active = isActive(run);
  const every = active ? POLL_MS : false;
  const progress = useQuery({ queryKey: ["run", run.run_id, "progress"], queryFn: () => api.getRunProgress(run.run_id), refetchInterval: every });
  const attempts = useQuery({ queryKey: ["run", run.run_id, "attempts"], queryFn: () => api.getRunAttempts(run.run_id), refetchInterval: every });
  const items = useQuery({ queryKey: ["review", "items", run.run_id], queryFn: () => api.listReviewItems(run.run_id), refetchInterval: every });
  const [chosen, setChosen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const companies = progress.data?.companies ?? [];
  const company = companies.find((c) => c.company_id === chosen) ?? companies[0];
  const toReview = (c: CompanyProgress) => (items.data?.items ?? []).filter((i: ReviewItem) => i.payload.company_id === c.company_id).length;

  async function act(fn: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await fn();
      // The run entry too: a resumed run turns active again, which switches the 3 s polling back on.
      await Promise.all([refetchRun(), progress.refetch(), attempts.refetch()]);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const resume = () => act(() => api.resumeRun(run.run_id));

  return (
    <section className="scr">
      <ScreenHead screen="Monitor" crumbs={<span className="mono scr-run">{run.run_id} · {label(run)}</span>}>
        <a className="button-link secondary" href={`#/argus/inspector/${encodeURIComponent(run.run_id)}`}>Open inspector</a>
        {run.status === "running" && <button type="button" className="secondary scr-stop" disabled={busy} onClick={() => void act(() => api.cancelRun(run.run_id))}>Stop run</button>}
      </ScreenHead>
      {error && <p className="decision-error" role="alert">{error}</p>}
      <Kpis run={run} companies={companies} reviewCount={run.review_count} />
      {company && (
        <>
          <p className="mon-company"><span className="mon-company-name">{company.name}</span> · stages</p>
          <div className="mon-stages">
            {STAGES.map((stage) => <StageCard key={stage} stage={stage} company={company} busy={busy} onResume={resume} />)}
          </div>
          {attempts.data && attempts.data.length > 0 && <AttemptLine attempts={attempts.data} />}
        </>
      )}
      <div className="scr-table mon-table" role="region" aria-label="Companies" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th scope="col">Company</th>
              {STAGES.map((s) => <th key={s} scope="col">{STAGE_LABEL[s]}</th>)}
              <th scope="col">Progress</th>
              <th scope="col">Needs you</th>
            </tr>
          </thead>
          <tbody>
            {companies.map((c) => (
              <CompanyRow key={c.company_id} c={c} runId={run.run_id} chosen={c === company} reviews={toReview(c)} busy={busy} onChoose={() => setChosen(c.company_id)} onResume={resume} />
            ))}
          </tbody>
        </table>
      </div>
      <footer className="mon-foot">
        <span>{companies.length} of {companies.length} shown</span>
        <span>{GLYPH.done} done · {GLYPH.running} running · {GLYPH.failed} failed · {GLYPH.not_reached} pending</span>
      </footer>
    </section>
  );
}

function Kpis({ run, companies, reviewCount }: { run: RunManifest; companies: CompanyProgress[]; reviewCount: number }) {
  const pct = runPercent(run);
  const squares = Math.floor(pct / 10);
  const stageIs = (c: CompanyProgress, s: string) => STAGES.some((k) => c.stages[k]?.status === s);
  const input = run.input_tokens;
  const cache = input ? Math.round((100 * (run.cache_read_tokens ?? 0)) / input) : null;
  const minutes = Math.max(0, Math.round(((isActive(run) ? dateNow() : Date.parse(run.updated_at)) - Date.parse(run.created_at)) / 60000));
  return (
    <div className="mon-kpis">
      <div className="mon-kpi">
        <span className="mon-bar" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < squares ? "on" : ""} />)}</span>
        <span><b>{run.completed_count + run.failed_count} / {run.company_count}</b> companies · {pct}%</span>
      </div>
      <div className="mon-kpi"><span><b>{companies.filter((c) => stageIs(c, "running")).length}</b> active · <b className="mon-red">{companies.filter((c) => stageIs(c, "failed")).length}</b> failed</span></div>
      <div className="mon-kpi"><span><b className="mon-amber">{reviewCount}</b> values need review</span></div>
      <div className="mon-kpi"><span><b>{tokenText(run.input_tokens + run.output_tokens)}</b> tokens · ${run.estimated_cost_usd.toFixed(2)}{cache !== null && ` · ${cache} % cached`}</span></div>
      <div className="mon-kpi mon-elapsed"><span>{minutes} min elapsed</span></div>
    </div>
  );
}

function StageCard({ stage, company, busy, onResume }: { stage: Stage; company: CompanyProgress; busy: boolean; onResume: () => void }) {
  const p = company.stages[stage];
  return (
    <div className={`mon-stage mon-${p.status}`}>
      <p className="mon-stage-top"><b>{STAGE_LABEL[stage]}</b> <span className="mono">{p.status === "not_reached" ? "–" : clock(p.started_at, p.ended_at, dateNow())}</span></p>
      <p className="mon-stage-status"><i aria-hidden="true" />{STATUS_WORD[p.status]}</p>
      <p className="mon-stage-line">{stageLine(stage, p)}</p>
      {p.status === "failed" && <button type="button" disabled={busy} onClick={onResume}>Resume from checkpoint</button>}
    </div>
  );
}

function AttemptLine({ attempts }: { attempts: { attempt_no: number; status: string; resumed_from: number | null }[] }) {
  const last = attempts[attempts.length - 1];
  return (
    <p className="mon-attempt mono">
      attempt {last.attempt_no} of {attempts.length} · {last.status}{last.resumed_from !== null && ` · resumed from attempt ${last.resumed_from}`}
    </p>
  );
}

function CompanyRow({ c, runId, chosen, reviews, busy, onChoose, onResume }: { c: CompanyProgress; runId: string; chosen: boolean; reviews: number; busy: boolean; onChoose: () => void; onResume: () => void }) {
  const status = companyStatus(c);
  const pct = c.percent;
  const failed = status === "failed";
  return (
    <tr className={chosen ? "mon-row on" : "mon-row"} aria-current={chosen || undefined} {...activatable(onChoose)}>
      <th scope="row"><b>{c.name}</b> <span className={`mon-word mon-w-${status}`}>{status}</span></th>
      {STAGES.map((s) => {
        const st = c.stages[s].status;
        return <td key={s}><span role="img" aria-label={`${STAGE_LABEL[s]}: ${st}`} className={`mon-glyph mon-g-${st}`}>{GLYPH[st]}</span></td>;
      })}
      <td className="mon-pct"><span className="mon-bar" aria-hidden="true">{Array.from({ length: 10 }, (_, i) => <i key={i} className={i < Math.floor((pct ?? 0) / 10) ? "on" : ""} />)}</span> {pct === null ? "—" : `${Math.round(pct)}%`}</td>
      <td className="mon-need">
        {failed ? <button type="button" className="link-button" disabled={busy} onClick={(e) => { e.stopPropagation(); onResume(); }}>Resume</button>
          : reviews > 0 ? <a href={`#/argus/review/${encodeURIComponent(runId)}`} onClick={(e) => e.stopPropagation()}>{reviews} to review</a> : "—"}
      </td>
    </tr>
  );
}
