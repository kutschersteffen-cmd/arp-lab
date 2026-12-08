import { useState } from "react";
import { api } from "../../api/client";
import { announce } from "../../lib/announce";
import { useMe } from "../../lib/reviewer";
import { decideBlock } from "../../lib/reviewKeys";
import type { ResultRow } from "../../lib/argusFlow";

/** The one action a waiting value offers first: approve it, or (for a value not found) confirm that it is not disclosed. */
const primaryLabel = (r: Pick<ResultRow, "notFound" | "accepted">): string =>
  r.accepted !== undefined ? "Accept new" : r.notFound ? "Confirm not disclosed" : "✓ Approve";

/** The decision cell of a results row: one primary action, "Review →" to the detail and "⋯" for everything else.
 * The primary action approves in one click when nothing else is needed (a fresh value that no one decided yet);
 * otherwise it opens the full controls under the row. */
export function ResultDecision({ runId, row, href, onDone, open, onToggle }: {
  runId: string;
  row: ResultRow & { item: NonNullable<ResultRow["item"]> };
  href: string;
  onDone: () => void;
  open: boolean;
  onToggle: () => void;
}) {
  const me = useMe();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const block = decideBlock(row.item, me);
  const quick = row.item.state === "pending" && !row.item.escalated && !row.companyLevel;

  async function approve() {
    setBusy(true);
    setError(null);
    try {
      const ctx = await api.getItemContext(runId, row.key);
      await api.decideItem(runId, row.key, { decision: "approve", reason_code: "confirmed", corrected_value: null, correction_citation: null, comment: null, context_etag: ctx.etag });
      announce("Approved.");
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <span className="argus-actions">
        {quick ? (
          <button type="button" className="argus-primary" data-primary disabled={!!block || busy} title={block ?? undefined} onClick={() => void approve()}>{primaryLabel(row)}</button>
        ) : (
          <button type="button" className="argus-primary" data-primary aria-expanded={open} onClick={onToggle}>Decide…</button>
        )}
        {!row.companyLevel && <a className="argus-review-link" href={href}>Review →</a>}
        <button type="button" className="argus-more" aria-label="More" aria-expanded={open} onClick={onToggle}>⋯</button>
      </span>
      {error && <span className="error-text argus-actions-error" role="alert">{error}</span>}
    </>
  );
}
