import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { FieldCard, ItemPanel } from "../components/review/ItemPanel";
import { announce } from "../lib/announce";
import { ARGUS_RUN_TYPES, label as runLabel } from "../lib/argusStart";
import { useRuns } from "../lib/hubData";
import { queryKeys } from "../lib/queryClient";
import { neighbour } from "../lib/rowFocus";
import { OPEN_ONLY, itemsFor, reviewRow, type ReviewPill, type ReviewRow } from "../lib/reviewRows";
import { itemTitle } from "../lib/itemTitle";
import type { ItemDecisionBody, ReviewItem } from "../types";

const itemKeyOf = (i: ReviewItem) => `${i.run_id}/${i.item_key}`;
const PILLS: [ReviewPill, string][] = [["needs", "Needs you"], ["disagrees", "Verifier disagrees"], ["failed", "Failed"]];
const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));

/** #/argus/review[/<run id>[/<item key>]]: the open values of a run (or of every Argus run), one table, one item decided at a time. */
export function ArgusReview({ runId, itemKey }: { runId: string | null; itemKey: string | null }) {
  const { runs } = useRuns();
  const [pill, setPill] = useState<ReviewPill>("needs");
  const [picked, setPicked] = useState<string | null>(itemKey ? `${runId}/${itemKey}` : null);
  const [done, setDone] = useState<Set<string>>(new Set());
  const [overriding, setOverriding] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const list = useQuery({
    queryKey: [...queryKeys.reviewItems, "argus", runId],
    queryFn: () => api.listReviewItems(runId ?? undefined).then((r) => (runId ? r.items : r.items.filter((i) => ARGUS_RUN_TYPES.includes(i.run_type)))),
  });
  // Newest run first when there is no run id.
  const created = useMemo(() => new Map((runs ?? []).map((r) => [r.run_id, r.created_at])), [runs]);
  const open = useMemo(
    () => (list.data ?? []).filter((i) => !done.has(itemKeyOf(i))).sort((a, b) => (created.get(b.run_id) ?? "").localeCompare(created.get(a.run_id) ?? "")),
    [list.data, done, created],
  );
  const rows: ReviewRow[] = useMemo(() => itemsFor(open, pill).map(reviewRow), [open, pill]);
  const at = Math.max(0, rows.findIndex((r) => r.key === picked));
  const chosen = rows[at] ?? null;

  const context = useQuery({
    queryKey: ["review", "context", chosen?.item.run_id, chosen?.key],
    queryFn: () => api.getItemContext(chosen!.item.run_id, chosen!.item.item_key),
    enabled: !!chosen,
  });
  const ctx = context.data;
  const openOnly = !!chosen && OPEN_ONLY.includes(chosen.item.kind);
  const canDecide = !!chosen && !!ctx && !busy && !openOnly;

  function choose(to: number) {
    const next = rows[Math.min(Math.max(to, 0), rows.length - 1)];
    if (!next) return;
    setPicked(next.key);
    setOverriding(false);
    setError(null);
  }

  async function decide(decision: ItemDecisionBody["decision"], extra: Partial<ItemDecisionBody> = {}) {
    if (!chosen || !ctx || busy) return;
    setBusy(true);
    setError(null);
    const evidence = ctx.evidence?.[0];
    const body: ItemDecisionBody = {
      decision, reason_code: decision === "approve" ? "confirmed" : "other", corrected_value: null, correction_citation: null, comment: null, context_etag: ctx.etag, ...extra,
    };
    if (decision === "correct" && evidence) body.correction_citation = { doc_id: evidence.doc_id, doc_type: evidence.doc_type, quote: evidence.quote };
    try {
      await api.decideItem(chosen.item.run_id, chosen.item.item_key, body);
      announce(`${{ approve: "Approved", reject: "Rejected", correct: "Corrected", escalate: "Escalated" }[decision]}: ${itemTitle(chosen.item)}`);
      const next = neighbour(rows, at);
      setDone((d) => new Set(d).add(chosen.key));
      setPicked(next?.key ?? null);
      setOverriding(false);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  // ↓ ↑ choose, A approves, R rejects, O opens Override, unless the focus is in a field.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (typing(e.target) || e.ctrlKey || e.metaKey || e.altKey) return;
      const k = e.key.toLowerCase();
      if (k === "arrowdown" || k === "arrowup") {
        e.preventDefault();
        choose(at + (k === "arrowdown" ? 1 : -1));
      } else if (!canDecide) return;
      else if (k === "a") void decide("approve");
      else if (k === "r") void decide("reject");
      else if (k === "o") setOverriding(true);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const run = runId ? (runs ?? []).find((r) => r.run_id === runId) : null;
  const count = (p: ReviewPill) => itemsFor(open, p).length;

  return (
    <section className="rv" aria-label="Review">
      <header className="rv-head">
        <h1>Review {runId && <span>/ <b>{runId}</b>{run && ` · ${runLabel(run)}`}</span>}</h1>
        <p className="rv-need">{open.length} need you</p>
      </header>
      <div className="rv-body">
        <div className="rv-main">
          <div className="rv-pills">
            {PILLS.map(([id, name]) => (
              <button key={id} type="button" aria-pressed={pill === id} onClick={() => setPill(id)}>{name} · {count(id)}</button>
            ))}
          </div>
          {list.isError && <p className="rv-error" role="alert">Open items could not be loaded.</p>}
          <div className="rv-table" role="group" aria-label="Open items">
            <div className="rv-row rv-row-head" aria-hidden="true">
              <span>Company</span><span>Field</span><span>Period</span><span>Value</span><span>Conf</span><span>Verifier</span><span>Review reason</span>
            </div>
            <div className="rv-rows">
              {list.isPending && <p className="rv-empty" role="status">Loading…</p>}
              {list.isSuccess && rows.length === 0 && <p className="rv-empty">Nothing is waiting here.</p>}
              {rows.map((r, i) => (
                <div key={r.key} className="rv-row" role="button" tabIndex={0} aria-current={i === at}
                  onClick={() => choose(i)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), choose(i))}>
                  <span>{r.company}{!runId && <small>{r.item.run_id.slice(0, 8)}</small>}</span>
                  <span className="rv-dim">{r.field}</span>
                  <span className="rv-dim">{r.period}</span>
                  <span className="rv-num">{r.value}</span>
                  <span className="rv-num rv-dim">{r.confidence}</span>
                  <span className={`rv-verifier rv-${r.verifier}`}>{r.verifier}</span>
                  <span>{r.reason}</span>
                </div>
              ))}
            </div>
          </div>
          <FieldCard ctx={ctx} />
        </div>
        {chosen && (
          <ItemPanel key={chosen.key} row={chosen} ctx={ctx} loadFailed={context.isError} openOnly={openOnly} overriding={overriding && canDecide} ready={!!ctx && !busy} error={error}
            onDecide={(d) => void decide(d)} onOpenOverride={() => setOverriding(true)} onCloseOverride={() => setOverriding(false)}
            onOverride={(value) => void decide("correct", { corrected_value: { value } })} />
        )}
      </div>
    </section>
  );
}
