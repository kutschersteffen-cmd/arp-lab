import type { CompanyResult, Scale } from "../../lib/ratingBoard";
import { Letter } from "./shared";

export interface Moved { issuer_ref: string; company: string; from: string; to: string; up: boolean }

/** The result column: who got which letter, and who the last change moved. */
export function LiveResult({ scale, companies, follow, onFollow, moved, waiting, error, busy }: {
  scale: Scale; companies: CompanyResult[]; follow: string | null; onFollow: (ref: string) => void; moved: Moved[] | null; waiting: string | null; error: string | null; busy: boolean;
}) {
  const counts = scale.bands.map((b) => companies.filter((c) => c.letter === b.letter).length);
  const top = Math.max(1, ...counts);
  const arrow = new Map((moved ?? []).map((m) => [m.issuer_ref, m.up]));
  return (
    <aside className="rb-panel rb-result" aria-label="Live result" aria-busy={busy}>
      <h2 className="rb-h2"><span>Live result</span><span className="rb-dim">{companies.length} companies</span></h2>
      {error && <p className="error-text" role="alert">{error}</p>}
      {waiting ? (
        <p className="rb-dim">{waiting}</p>
      ) : (
        <>
          <p className="rb-note" data-moved={moved?.length ? "" : undefined} aria-live="polite">
            {moved === null ? "Change something and see who moves."
              : moved.length === 0 ? "Last change moved no company."
                : `Last change moved ${moved.length}: ${moved.map((m) => `${m.company} ${m.from} → ${m.to}`).join(", ")}`}
          </p>
          <div className="rb-hist" aria-hidden="true">
            {counts.map((n, i) => (
              <div key={scale.bands[i].letter}><span>{n}</span><i style={{ height: `${(n / top) * 30 + 2}px` }} /><span>{scale.bands[i].letter}</span></div>
            ))}
          </div>
          <div className="rb-crows">
            {companies.map((c) => (
              <button key={c.issuer_ref} type="button" className="rb-crow" aria-pressed={c.issuer_ref === follow} onClick={() => onFollow(c.issuer_ref)}>
                <span className="rb-crow-name">{c.company ?? c.issuer_ref}</span>
                <Letter scale={scale} letter={c.letter} />
                <span className="rb-mono">{c.score ?? "–"}</span>
                <span className="rb-arrow" data-up={arrow.get(c.issuer_ref) ? "" : undefined} aria-label={arrow.has(c.issuer_ref) ? (arrow.get(c.issuer_ref) ? "moved up" : "moved down") : undefined}>
                  {arrow.has(c.issuer_ref) ? (arrow.get(c.issuer_ref) ? "▲" : "▼") : ""}
                </span>
              </button>
            ))}
          </div>
          <p className="rb-dim rb-note">Click a company to follow its values.</p>
        </>
      )}
      <p className="rb-dim rb-note">Weights and bands are set by analysts, not calibrated.</p>
    </aside>
  );
}
