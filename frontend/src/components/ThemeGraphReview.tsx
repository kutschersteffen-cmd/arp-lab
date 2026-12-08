import { useState } from "react";
import { errorDetail } from "../lib/themeLayers";

export type Decision = "approve" | "reject";

interface Props {
  /** What is being decided, for the box's label: "Porous transport layer", "PRODUCES Bipolar plate". */
  about: string;
  onReview: (decision: Decision, reason: string) => Promise<unknown>;
}

/** Approve or reject one proposed node or link. The reason is required; an API error is shown as returned. */
export function ReviewBox({ about, onReview }: Props) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const decide = async (decision: Decision) => {
    setBusy(true);
    setError(null);
    try {
      await onReview(decision, reason.trim());
      setReason("");
    } catch (e) {
      setError(errorDetail(e));
    } finally {
      setBusy(false);
    }
  };
  const blocked = busy || reason.trim() === "";
  return (
    <div className="tg-review">
      <label>Reason<input type="text" aria-label={`Reason for ${about}`} value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      <div className="tg-review-actions">
        <button type="button" disabled={blocked} onClick={() => decide("approve")}>Approve</button>
        <button type="button" disabled={blocked} onClick={() => decide("reject")}>Reject</button>
      </div>
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}
