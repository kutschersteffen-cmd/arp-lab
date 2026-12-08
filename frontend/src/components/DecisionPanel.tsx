import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { announce } from "../lib/announce";
import { ARGUS_RUN_TYPES } from "../lib/argusStart";
import { itemTitle } from "../lib/itemTitle";
import { reasonSentence } from "../lib/routeReasons";
import { OPEN_ONLY } from "../lib/reviewRows";
import type { ReviewItem } from "../types";

/** Decide one review item in place: the value, why it is flagged and the quoted passage, with Approve and Send back. */
export function DecisionPanel({ item, onDecided, onClose }: { item: ReviewItem; onDecided?: () => void; onClose?: () => void }) {
  const { run_id: runId, item_key: itemKey } = item;
  const context = useQuery({ queryKey: ["review", "context", runId, itemKey], queryFn: () => api.getItemContext(runId, itemKey) });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const title = itemTitle(item);
  const reviewHref = ARGUS_RUN_TYPES.includes(item.run_type) ? `#/argus/review/${encodeURIComponent(runId)}/${encodeURIComponent(itemKey)}` : "#/review";

  useEffect(() => {
    setNote(null);
    setError(null);
  }, [runId, itemKey]);
  // The note stays 8 seconds.
  useEffect(() => {
    if (!note) return;
    const t = window.setTimeout(() => setNote(null), 8000);
    return () => window.clearTimeout(t);
  }, [note]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose?.();
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);

  const ctx = context.data;
  // An extraction value, else the item's own field, else a theme match's verdict.
  const raw = ctx?.value?.value ?? (item.payload.field as { value?: unknown } | undefined)?.value ?? item.payload.verdict;
  const evidence = ctx?.evidence[0];
  const reasons = (ctx?.route_reasons ?? []).filter((r) => !r.startsWith("check:")).map(reasonSentence).join(" ");

  async function decide(decision: "approve" | "reject") {
    if (!ctx) return;
    setError(null);
    try {
      await api.decideItem(runId, itemKey, { decision, reason_code: decision === "approve" ? "confirmed" : "other", corrected_value: null, correction_citation: null, comment: null, context_etag: ctx.etag });
      const text = `${decision === "approve" ? "Approved" : "Sent back"}: ${title}`;
      announce(text);
      setNote(text);
      onDecided?.();
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <section className="decision" aria-label="Decision">
      <p className="decision-title">{title}</p>
      {context.isError && <p className="decision-error" role="alert">Could not load this item.</p>}
      {ctx && (
        <>
          <p className="decision-value">{raw === null || raw === undefined ? "—" : String(raw)}</p>
          {reasons && <p className="decision-reason">{reasons}</p>}
          {evidence && (
            <blockquote className="decision-quote">
              {evidence.quote}
              <cite>{evidence.title ?? evidence.source_filename ?? evidence.doc_id}{evidence.page !== null && ` · p. ${evidence.page}`}</cite>
            </blockquote>
          )}
        </>
      )}
      {error && <p className="decision-error" role="alert">{error}</p>}
      <div className="decision-actions">
        {ctx && !note && !OPEN_ONLY.includes(item.kind) && (
          <>
            <button type="button" onClick={() => void decide("approve")}>Approve</button>
            <button type="button" className="secondary" onClick={() => void decide("reject")}>Send back</button>
          </>
        )}
        <a href={reviewHref}>Open →</a>
      </div>
      <p className="decision-note" aria-live="polite">
        {note && (
          <>
            {note} <a href={reviewHref}>Open in Review</a>
          </>
        )}
      </p>
    </section>
  );
}
