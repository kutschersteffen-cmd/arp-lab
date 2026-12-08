import { useRef } from "react";
import {
  addThreshold, betterOf, findMetric, flipBetter, mapMetric, metricAt, moveThreshold, snapTo, stepFor,
  type Better, type CompanyResult, type Metric, type MetricAt, type MissingPolicy, type RatingField, type Threshold,
} from "../../lib/ratingBoard";
import { Slider } from "./Slider";
import { useBoard } from "./dnd";
import { Segs, type Edit } from "./shared";

/** Each missing policy: its menu label and the short form under the strip. */
const MISSING: [MissingPolicy, string, string][] = [
  ["reweight", "Missing: skip and reweight", "skip and reweight"],
  ["score_0", "Missing: counts as 0", "counts as 0"],
  ["exclude", "Missing: no score for the theme", "no score for the theme"],
];
const BETTER: [Better, string][] = [["higher", "higher is better"], ["lower", "lower is better"]];
const AWAITING_TEXT = "Click the strip where a threshold should go. The system never invents one.";

/** One of four shades for how many of the metric's points a company got; none when it has no value. */
const shade = (points: number | null, max: number, waiting: boolean) => (points == null || waiting ? "n" : String(Math.max(0, Math.min(3, Math.round((points / (max || 1)) * 3)))));

const fmtValue = (v: unknown) => (typeof v === "boolean" ? (v ? "yes" : "no") : String(v));

type Row = { c: CompanyResult; ind: CompanyResult["indicators"][string] };

/** A numeric metric: one dot per company at its value on a strip, the thresholds as handles, and the threshold list. */
function NumericStrip({ edit, at, m, name, unit, withValue, known, follow }: {
  edit: Edit; at: MetricAt; m: Metric; name: string; unit: string; withValue: Row[]; known: boolean; follow: string | null;
}) {
  const { edit: canEdit } = useBoard();
  const track = useRef<HTMLDivElement>(null);
  const rule = m.rule;
  const waiting = rule.type === "scale" && rule.bands.length === 0;
  const values = withValue.map((x) => Number(x.ind.value)).filter((v) => Number.isFinite(v));
  const bands = rule.type === "scale" ? rule.bands : [];
  const all = [...values, ...bands.map((b) => b.value)];
  const step = stepFor(values);
  // the strip starts at 0 unless every value is far from it (years): then it fits the values
  const top = Math.max(...all, 1), bottom = all.length && Math.min(...all) > top * 0.5 ? Math.min(...all) : Math.min(...all, 0);
  const pad = (top - bottom) * 0.08 || 1;
  const lo = Math.floor(bottom - (all.length ? pad : 0)), hi = Math.ceil(top + pad);
  const pos = (x: number) => `${Math.max(0, Math.min(100, ((x - lo) / (hi - lo)) * 100))}%`;
  const median = values.length ? [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)] : (lo + hi) / 2;
  const better = betterOf(bands);
  /** Changes the thresholds as one undo step. */
  const patchBands = (fn: (b: Threshold[]) => Threshold[]) =>
    edit.replace((d) => mapMetric(d, at, (x) => (x.rule.type === "scale" ? { ...x, rule: { type: "scale", bands: fn(x.rule.bands) } } : x)));
  /** Changes the thresholds in the middle of a drag (after `begin`). */
  const tweakBands = (fn: (b: Threshold[]) => void) => edit.tweak((d) => { const r = metricAt(d, at).rule; if (r.type === "scale") fn(r.bands); });
  const add = (v: number) => known && patchBands((b) => addThreshold(b, snapTo(v, step)));
  return (
    <>
      <div
        ref={track}
        className="rb-strip"
        data-rank={rule.type === "rank" ? "" : undefined}
        data-waiting={waiting ? "" : undefined}
        onClick={(e) => {
          if (!canEdit || rule.type !== "scale" || !known) return;
          const rect = e.currentTarget.getBoundingClientRect();
          add(rect.width > 0 ? lo + ((e.clientX - rect.left) / rect.width) * (hi - lo) : median);
        }}
      >
        {withValue.map(({ c, ind }, k) => (
          <span key={c.issuer_ref} className="rb-dot" data-shade={shade(ind.points, ind.max_points, waiting)} data-me={c.issuer_ref === follow ? "" : undefined}
            style={{ left: pos(Number(ind.value)), top: 10 + (k % 3) * 15 }} title={`${c.company}: ${fmtValue(ind.value)} → ${waiting ? "–" : ind.points} points`} />
        ))}
        {bands.map((b, i) => {
          const prev = bands[i - 1]?.value, next = bands[i + 1]?.value;
          const min = better === "higher" ? (next !== undefined ? next + step : lo) : (prev !== undefined ? prev + step : lo);
          const max = better === "higher" ? (prev !== undefined ? prev - step : hi) : (next !== undefined ? next - step : hi);
          return (
            <Slider key={i} className="rb-thr" style={{ left: pos(b.value) }} label={`Threshold ${i + 1}`} value={b.value} min={Math.min(min, b.value)} max={Math.max(max, b.value)}
              from={lo} to={hi} track={track} step={step} snap={(v) => snapTo(v, step)} disabled={!canEdit} onBegin={edit.begin}
              onChange={(v) => edit.tweak((d) => { const r = metricAt(d, at).rule; if (r.type === "scale") r.bands = moveThreshold(r.bands, i, v); })}>
              <span className="rb-thr-tag">{b.value}</span>
            </Slider>
          );
        })}
        <span className="rb-axis"><span>{lo}</span><span>{name}{unit}</span><span>{hi}</span></span>
      </div>
      <p className="rb-dim rb-note">
        {!known ? "Loading the companies' values…"
          : rule.type === "rank" ? "Points = rank among the companies in this rating, 0 to 3."
          : waiting ? AWAITING_TEXT : "Drag a threshold, drag the points number, or click the strip to add a threshold."}
      </p>
      {rule.type === "scale" && (
        <ul className="rb-thr-list" aria-label="Thresholds">
          {bands.map((b, i) => (
            <li key={i}>
              <span className="rb-mono">{b.op} {b.value}</span> →
              <Slider className="rb-scrub" label={`Points at threshold ${i + 1}`} title="Points: drag left or right" value={b.score} min={0} max={20} pxPerUnit={10} disabled={!canEdit} onBegin={edit.begin}
                onChange={(v) => tweakBands((bs) => { bs[i].score = v; })}>{b.score}</Slider> points
              {canEdit && <button type="button" className="rb-x" aria-label={`Remove threshold ${i + 1}`} onClick={() => patchBands((bs) => bs.filter((_, j) => j !== i))}>×</button>}
            </li>
          ))}
          {canEdit && <li><button type="button" className="rb-quiet" onClick={() => add(median)}>Add threshold</button></li>}
        </ul>
      )}
    </>
  );
}

/** The open metric: how it scores, with the companies as dots on a strip (numbers) or in buckets (yes/no and lists). */
export function MetricDetail({ edit, field, fieldId, companies, follow }: { edit: Edit; field: RatingField | undefined; fieldId: string; companies: CompanyResult[]; follow: string | null }) {
  const { edit: canEdit } = useBoard();
  const at = findMetric(edit.draft, fieldId);
  if (!at) return null;
  const m = metricAt(edit.draft, at);
  const name = field?.name ?? fieldId;
  const pillar = edit.draft.pillars[at[0]];
  const here = `${pillar.name} › ${pillar.themes[at[1]].name}`;
  const patch = (fn: (x: Metric) => Metric) => edit.replace((d) => mapMetric(d, at, fn));
  const rows: Row[] = companies.map((c) => ({ c, ind: c.indicators[fieldId] })).filter((x) => x.ind);
  const withValue = rows.filter((x) => x.ind.value != null && !x.ind.missing);
  const known = rows.length > 0; // the companies' values arrive with the first preview that holds this metric
  const missing = rows.filter((x) => x.ind.missing || x.ind.value == null);
  const numeric = field && !["boolean", "enum"].includes(field.data_type);
  const rule = m.rule;
  const pickBetter = (v: Better) =>
    patch((x) => (x.rule.type === "rank" ? { ...x, rule: { type: "rank", better: v } } : x.rule.type === "scale" ? { ...x, rule: { type: "scale", bands: flipBetter(x.rule.bands, v) } } : x));

  return (
    <section className="rb-panel" aria-label={`Metric ${name}`}>
      <h2 className="rb-h2"><span>{name}</span><span className="rb-dim">{here} · dots are companies</span></h2>
      <div className="rb-row rb-between">
        {numeric ? (
          <Segs label="How it scores" value={rule.type === "rank" ? "rank" : "scale"} disabled={!canEdit}
            options={[["scale", "Thresholds"], ["rank", "Rank among companies"]]}
            onPick={(v) => patch((x) => ({ ...x, rule: v === "rank" ? { type: "rank", better: "higher" } : { type: "scale", bands: [] } }))} />
        ) : <span className="rb-tag">{rule.type === "yes_no" ? "Yes / no" : "Points per value"}</span>}
        {(rule.type === "scale" || rule.type === "rank") && (
          <Segs label="Which direction is better" value={rule.type === "rank" ? rule.better : betterOf(rule.bands)} disabled={!canEdit} options={BETTER} onPick={pickBetter} />
        )}
        <select aria-label="Missing value" value={m.missing_policy} disabled={!canEdit} onChange={(e) => patch((x) => ({ ...x, missing_policy: e.target.value as MissingPolicy }))}>
          {MISSING.map(([k, text]) => <option key={k} value={k}>{text}</option>)}
        </select>
      </div>

      {numeric && (rule.type === "scale" || rule.type === "rank") && (
        <NumericStrip edit={edit} at={at} m={m} name={name} unit={field?.unit ? ` (${field.unit})` : ""} withValue={withValue} known={known} follow={follow} />
      )}

      {(rule.type === "yes_no" || rule.type === "enum") && (
        <div className="rb-buckets">
          {(rule.type === "yes_no" ? [true, false] : Object.keys(rule.map)).map((val) => {
            const pts = rule.type === "yes_no" ? (val ? 1 : 0) : rule.map[val as string];
            const cs = withValue.filter((x) => x.ind.value === val);
            return (
              <div key={String(val)} className="rb-bucket">
                <div><span className="rb-tag">{fmtValue(val)}</span> →{" "}
                  {rule.type === "enum" ? (
                    <Slider className="rb-scrub" label={`Points for ${val}`} title="Points: drag left or right" value={pts} min={0} max={20} pxPerUnit={10} disabled={!canEdit} onBegin={edit.begin}
                      onChange={(v) => edit.tweak((d) => { const r = metricAt(d, at).rule; if (r.type === "enum") r.map[val as string] = v; })}>{pts}</Slider>
                  ) : pts} points</div>
                <div>{cs.map(({ c, ind }) => (
                  <span key={c.issuer_ref} className="rb-cdot" data-shade={shade(ind.points, ind.max_points, false)} data-me={c.issuer_ref === follow ? "" : undefined}>{c.company}</span>
                ))}{cs.length === 0 && <span className="rb-dim">no company</span>}</div>
              </div>
            );
          })}
        </div>
      )}
      {missing.length > 0 && <p className="rb-dim rb-note">No value: {missing.map((x) => x.c.company).join(", ")} · {MISSING.find((x) => x[0] === m.missing_policy)![2]}</p>}
    </section>
  );
}
