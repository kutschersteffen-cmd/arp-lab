import type { OverlayStatus, Rating } from "../../lib/transitionWorkbench";
import { statusLabel } from "../../lib/transitionWorkbench";

const RATING_WORD: Record<Rating, string> = { H: "high feasibility", M: "moderate", L: "low feasibility" };

/** A barrier rating: square dot plus the letter, coloured by the status scale (H is the feasible end). */
export function RatingMark({ rating }: { rating: Rating }) {
  return (
    <span className={`ti-rating ti-rating-${rating}`} title={RATING_WORD[rating]}>
      <span className="ti-dot" aria-hidden="true" />
      {rating}
    </span>
  );
}

/** D20 status label; amber only for ✎ Proposed (the One Signal Rule). */
export function StatusMark({ status, hasBundled = true }: { status: OverlayStatus; hasBundled?: boolean }) {
  return <span className={`ti-status ti-status-${status}${status === "proposed" ? " proposed-tag" : ""}`}>{statusLabel(status, hasBundled)}</span>;
}

/** A segmented 8px bar of ten segments with 2px gaps. */
export function SegBar({ lit, tone = "ink" }: { lit: number; tone?: "ink" | "risk" }) {
  return (
    <span className={`ti-seg ti-seg-${tone}`} aria-hidden="true">
      {Array.from({ length: 10 }, (_, i) => <span key={i} className={i < lit ? "on" : undefined} />)}
    </span>
  );
}
