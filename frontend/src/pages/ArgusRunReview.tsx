import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { Modal } from "../components/Modal";
import { detailHref } from "../lib/argusDetail";
import { flowHref } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import { useMe } from "../lib/reviewer";
import type { ArgusFlow, RunReview } from "../types";
import "../styles/argusRunReview.css";

/** The server takes at most this many items in one bulk accept. */
const CHUNK = 200;

/** A number is grouped (4,210) except one that reads as a year (2030). */
const shown = (v: RunReview["look_at_items"][number]["value"]) =>
  v === null ? "—" : typeof v === "number" && !(Number.isInteger(v) && v >= 1900 && v <= 2100) ? v.toLocaleString("en") : String(v);

/** #/argus/<flow>/review: after the run, every value sorted into clean, to look at and not reported. */
export function ArgusRunReview({ flowId }: { flowId: string }) {
  const me = useMe();
  const canWrite = !!me && me.role !== "viewer";
  const [flow, setFlow] = useState<ArgusFlow | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [review, setReview] = useState<RunReview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [approved, setApproved] = useState<number | null>(null);
  const runId = flow?.run_id ?? null;

  useEffect(() => {
    api.getArgusFlow(flowId).then(setFlow, (e: Error) => setError(errorDetail(e)));
  }, [flowId]);
  const choice = flow?.schema_choice;
  useEffect(() => {
    if (!choice?.schema_id || !choice.version) return;
    let live = true;
    api.getSchema(choice.schema_id, choice.version).then((s) => live && setName(s.name), () => {});
    return () => {
      live = false;
    };
  }, [choice?.schema_id, choice?.version]);

  const load = useCallback(async () => {
    if (!runId) return;
    try {
      setReview(await api.getRunReview(runId));
    } catch (e) {
      setError(errorDetail(e as Error));
    }
  }, [runId]);
  useEffect(() => {
    void load();
  }, [load]);
  const running = review?.status === "running";
  useEffect(() => {
    if (!running) return;
    const t = setInterval(() => void load(), 2000);
    return () => clearInterval(t);
  }, [running, load]);

  async function start() {
    if (!runId) return;
    setBusy(true);
    setError("");
    try {
      setReview(await api.startRunReview(runId));
    } catch (e) {
      setError(errorDetail(e as Error));
    } finally {
      setBusy(false);
    }
  }

  async function approveClean() {
    if (!runId || !review) return;
    setBusy(true);
    setError("");
    let n = 0;
    try {
      for (let i = 0; i < review.clean_items.length; i += CHUNK) {
        n += (await api.bulkAcceptItems(runId, review.clean_items.slice(i, i + CHUNK))).accepted;
      }
    } catch (e) {
      setError(errorDetail(e as Error)); // an earlier chunk may already be final
    }
    try {
      if (n > 0) {
        setApproved(n);
        setReview(await api.startRunReview(runId)); // what was approved is no longer clean: sort the rest again
      }
    } catch (e) {
      setError(errorDetail(e as Error));
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }

  if (!flow) return <div className="page">{error ? <p className="error-text" role="alert">{error}</p> : <p className="muted" role="status">Loading…</p>}</div>;
  const back = <a className="button-link secondary" href={flowHref(flowId, 5)}>Back to Review</a>;
  if (!runId) return <div className="page"><h1>Run review</h1><p>Nothing has started yet.</p>{back}</div>;

  const n = review?.clean_items.length ?? 0;
  return (
    <div className="page argus-run-review">
      <header className="argus-rr-head">
        <div>
          <div className="argus-rr-kicker">RUN REVIEW</div>
          <h1>{name ?? "Run"} · what to look at</h1>
          {review?.status === "done" && <p className="argus-rr-sub">ARP read all {review.values} values once more after the run and sorted them for you</p>}
        </div>
        <div className="argus-rr-actions">
          {back}
          {canWrite && review?.status === "done" && n > 0 && (
            <button type="button" disabled={busy} onClick={() => setConfirming(true)}>Approve the {n} clean values</button>
          )}
        </div>
      </header>
      {error && <p className="error-text" role="alert">{error}</p>}
      {approved !== null && <p role="status">Approved {approved} values.</p>}
      {!review ? <p className="muted" role="status">Loading…</p> : review.status === "none" || review.status === "failed" ? (
        <div className="argus-rr-box">
          <p>{review.status === "failed" ? `The review did not finish: ${review.error ?? "unknown error"}` : "ARP has not sorted this run yet."}</p>
          {canWrite ? <button type="button" disabled={busy} onClick={() => void start()}>{review.status === "failed" ? "Run the review again" : "Sort the values"}</button>
            : <p className="muted">Starting the review needs the analyst role.</p>}
        </div>
      ) : review.status === "running" ? <p className="muted" role="status">Sorting the values…</p> : (
        <>
          <div className="argus-rr-tiles" role="group" aria-label="Run review">
            <div className="argus-rr-tile"><span>CLEAN</span><b className="argus-rr-clean">{review.clean}</b></div>
            <div className="argus-rr-tile"><span>LOOK AT</span><b className="await-text">{review.look_at}</b></div>
            <div className="argus-rr-tile"><span>NOT REPORTED</span><b>{review.not_reported}</b></div>
          </div>
          <section className="argus-rr-summary" aria-label="Summary">
            <span className="argus-rr-orb" aria-hidden="true" />
            <div>
              <h2>Summary</h2>
              <p>{review.summary || review.template}</p>
            </div>
          </section>
          <section className="argus-rr-table" aria-label={`${review.look_at} to look at`}>
            <h2>{review.look_at} to look at <span>sorted by how likely it is wrong</span></h2>
            {review.look_at_items.length > 0 && (
              <div className="table-wrap">
                <table className="data-table stack-on-phone">
                  <thead>
                    <tr><th scope="col">COMPANY</th><th scope="col">FIELD</th><th scope="col">VALUE</th><th scope="col">WHY</th><th scope="col"><span className="visually-hidden">Open</span></th></tr>
                  </thead>
                  <tbody>
                    {review.look_at_items.map((i) => (
                      <tr key={i.item_key}>
                        <td data-label="Company"><b>{i.company}</b></td>
                        <td data-label="Field">{i.field}</td>
                        <td data-label="Value" className="mono">{shown(i.value)}</td>
                        <td data-label="Why" className="await-text">{i.why}</td>
                        <td><a href={detailHref(flowId, i.item_key)}>Review →</a></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          {canWrite && <p><button type="button" className="link-button" disabled={busy} onClick={() => void start()}>Sort again</button></p>}
        </>
      )}
      {confirming && (
        <Modal title={`Approve ${n} values without opening them?`} onClose={() => setConfirming(false)} compact noClose>
          <p>They have a value, a high enough score, a grounded source and no second-model disagreement. Each one is recorded as approved by you; a sample still goes to a second reviewer.</p>
          <div className="row-actions">
            <button type="button" disabled={busy} onClick={() => void approveClean()}>{busy ? "Approving…" : `Approve ${n} values`}</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
