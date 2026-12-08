import { useRef } from "react";
import { letterFill, type CompanyResult } from "../../lib/ratingBoard";
import { Slider } from "./Slider";
import { useBoard } from "./dnd";
import type { Edit } from "./shared";

/** The letter bands on a 0 to 100 axis: drag a boundary; each company is a dot at its score, ringed when a rule moved its letter. */
export function BandsAxis({ edit, companies, follow }: { edit: Edit; companies: CompanyResult[]; follow: string | null }) {
  const { edit: canEdit } = useBoard();
  const track = useRef<HTMLDivElement>(null);
  const scale = edit.draft.scale;
  let top = 100;
  const regions = scale.bands.map((b) => {
    const lo = b.min ?? 0;
    const r = { letter: b.letter, lo, width: Math.max(0, top - lo) };
    top = lo;
    return r;
  });
  const scored = companies.filter((c) => c.score != null).sort((a, b) => a.score! - b.score!);
  return (
    <div className="rb-axis-wrap">
      <div className="rb-baxis" ref={track}>
        {regions.map((r) => (
          <span key={r.letter} className="rb-region" style={{ left: `${r.lo}%`, width: `${r.width}%`, background: letterFill(scale, r.letter) }}>{r.width > 5 ? r.letter : ""}</span>
        ))}
        {scale.bands.map((b, i) => b.min === null ? null : (
          <Slider key={b.letter} className="rb-bh" style={{ left: `${b.min}%` }} label={`Minimum score for ${b.letter}`} value={b.min}
            min={(scale.bands[i + 1]?.min ?? 0) + 1} max={(scale.bands[i - 1]?.min ?? 101) - 1} from={0} to={100} track={track} disabled={!canEdit}
            onBegin={edit.begin} onChange={(v) => edit.tweak((d) => { d.scale.bands[i].min = v; })}><span>{b.min}</span></Slider>
        ))}
        {scored.map((c, k) => (
          <span key={c.issuer_ref} className="rb-dot" data-ruled={c.rules_applied.length ? "" : undefined} data-me={c.issuer_ref === follow ? "" : undefined}
            style={{ left: `${c.score}%`, top: 40 + (k % 4) * 17, background: letterFill(scale, c.letter) }} title={`${c.company}: ${c.score} → ${c.letter}${c.rules_applied.length ? " (moved by a rule)" : ""}`} />
        ))}
      </div>
      <p className="rb-dim rb-note">Dashed ring: a rule moved this company away from the band its score falls in. Solid ring: the company you follow.</p>
    </div>
  );
}
