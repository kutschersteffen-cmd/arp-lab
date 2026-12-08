import { useRef } from "react";
import { addField, metricAt, moveMetric, moveTargets, removeMetric, setSplit, weightSum, type CompanyResult, type Draft, type MetricAt, type Target } from "../../lib/ratingBoard";
import { MoveTo } from "./Palette";
import { Slider } from "./Slider";
import { Draggable, DropZone, useBoard, type Payload } from "./dnd";
import { NameInput, Segs, type Edit } from "./shared";

const SHADES = [0.5, 0.32, 0.2, 0.12];
const pct = (x: number | null | undefined) => (x == null ? "–" : String(Math.round(x)));

/** A bar split by weights: drag a divider (or press the arrow keys on it) to move whole-number weight between its two neighbours. */
function WeightBar({ items, pick, edit, label, small }: { items: { name: string; weight: number }[]; pick: (d: Draft) => { weight: number }[]; edit: Edit; label: string; small?: boolean }) {
  const track = useRef<HTMLDivElement>(null);
  const { edit: canEdit } = useBoard();
  const total = weightSum(items) || 1;
  let before = 0;
  return (
    <div className={`rb-split ${small ? "rb-split-sm" : ""}`} ref={track} role="group" aria-label={label}>
      {items.map((x, i) => {
        const left = (before / total) * 100;
        before += x.weight;
        return (
          <span key={i} className="rb-seg" style={{ left: `${left}%`, width: `${(x.weight / total) * 100}%`, background: `rgb(86 174 177 / ${SHADES[i % 4]})` }} title={`${x.name} ${x.weight}`}>
            {(x.weight / total) * 100 > 30 && <span className="rb-seg-name">{x.name}</span>}
            <b className="rb-mono">{x.weight}</b>
          </span>
        );
      })}
      {items.slice(0, -1).map((x, i) => {
        const upTo = items.slice(0, i + 1).reduce((a, y) => a + y.weight, 0);
        const lo = upTo - x.weight;
        return (
          <Slider
            key={i}
            className="rb-divider"
            style={{ left: `${(upTo / total) * 100}%` }}
            label={`Weight between ${x.name} and ${items[i + 1].name}`}
            value={upTo}
            min={lo}
            max={upTo + items[i + 1].weight}
            from={0}
            to={total}
            track={track}
            disabled={!canEdit}
            onBegin={edit.begin}
            onChange={(v) => edit.tweak((d) => setSplit(pick(d), i, v - lo))}
          />
        );
      })}
    </div>
  );
}

function MetricCard({ at, name, open, onOpen, edit, row, targets }: { at: MetricAt; name: string; open: boolean; onOpen: () => void; edit: Edit; row: CompanyResult | undefined; targets: ReturnType<typeof moveTargets> }) {
  const { edit: canEdit } = useBoard();
  const m = metricAt(edit.draft, at);
  const waiting = m.rule.type === "scale" && m.rule.bands.length === 0;
  const ind = row?.indicators[m.field_id];
  const kind = { yes_no: "Yes / no", scale: "Thresholds", enum: "Points per value", rank: "Rank among companies" }[m.rule.type];
  return (
    <Draggable payload={{ kind: "metric", at }} label={name} className="rb-mcard" data-open={open ? "" : undefined} data-waiting={waiting ? "" : undefined}>
      <button type="button" className="rb-mcard-open" aria-expanded={open} onClick={onOpen}>
        <span className="rb-mcard-name">{name}</span>
        <small className="rb-dim">{kind}{waiting && <span className="rb-await"> · set thresholds</span>}</small>
      </button>
      <Slider className="rb-scrub" label={`Weight of ${name}`} title="Weight: drag left or right" value={m.weight} min={0} max={10} pxPerUnit={10}
        disabled={!canEdit} onBegin={edit.begin} onChange={(v) => edit.tweak((d) => { metricAt(d, at).weight = v; })}>×{m.weight}</Slider>
      <span className="rb-mono rb-dim rb-points" title="Points for the followed company">{ind && !ind.missing && ind.points != null ? `${ind.points}/${ind.max_points}` : "–"}</span>
      {canEdit && <MoveTo label={`Move ${name} to…`} targets={targets} onPick={(to) => edit.replace((d) => moveMetric(d, at, to))} onRemove={() => edit.replace((d) => removeMetric(d, at))} />}
    </Draggable>
  );
}

/** The pillar columns: weights, themes, metric cards and the places a card or a field can be dropped. */
export function Board({ edit, names, row, openField, onOpen }: { edit: Edit; names: Record<string, string>; row: CompanyResult | undefined; openField: string | null; onOpen: (field: string | null) => void }) {
  const { edit: canEdit, drag } = useBoard();
  const d = edit.draft;
  const targets = moveTargets(d);
  const acceptsDrop = (p: Payload) => p.kind === "field" || p.kind === "metric";
  const dropOn = (to: Target) => (p: Payload) => {
    if (p.kind === "field") {
      edit.replace((x) => addField(x, p.field, to));
      onOpen(p.field.field_id);
    } else if (p.kind === "metric") {
      edit.replace((x) => moveMetric(x, p.at, to));
    }
  };
  return (
    <>
      <div className="rb-panel">
        <h2 className="rb-h2"><span>Pillar weights</span><span className="rb-dim">drag a divider, or focus it and use the arrow keys</span></h2>
        <WeightBar items={d.pillars} pick={(x) => x.pillars} edit={edit} label="Pillar weights" />
      </div>
      <div className="rb-board">
        {d.pillars.map((p, pi) => (
          <section key={p.id} className="rb-col" aria-label={`Pillar ${p.name}`}>
            <div className="rb-col-head">
              <NameInput className="rb-name" label="Pillar name" value={p.name} disabled={!canEdit} onCommit={(v) => edit.set((x) => { x.pillars[pi].name = v; })} />
              <span className="rb-mono rb-accent" title="Pillar score of the followed company">{pct(row?.pillars[p.id]?.score)}</span>
            </div>
            <div className="rb-row">
              <span className="rb-dim">themes combine</span>
              <Segs label={`${p.name}: how themes combine`} value={p.combine} options={[["weighted", "weighted"], ["weakest", "weakest"]]} disabled={!canEdit} onPick={(v) => edit.set((x) => { x.pillars[pi].combine = v; })} />
            </div>
            {p.themes.length > 1 && <WeightBar small items={p.themes} pick={(x) => x.pillars[pi].themes} edit={edit} label={`Theme weights in ${p.name}`} />}
            {p.themes.map((t, ti) => (
              <DropZone key={t.id} className="rb-theme" accept={acceptsDrop} onDrop={dropOn({ theme: [pi, ti] })} aria-label={`Theme ${t.name}`} role="group">
                <div className="rb-theme-head">
                  <NameInput className="rb-name rb-name-sm" label="Theme name" value={t.name} disabled={!canEdit} onCommit={(v) => edit.set((x) => { x.pillars[pi].themes[ti].name = v; })} />
                  <span className="rb-mono rb-dim" title="Theme score of the followed company">{pct(row?.pillars[p.id]?.themes[t.id])}</span>
                </div>
                <Segs label={`${t.name}: how metrics combine`} value={t.combine} options={[["weighted", "weighted"], ["weakest", "weakest"], ["staircase", "staircase"]]} disabled={!canEdit}
                  onPick={(v) => edit.set((x) => { x.pillars[pi].themes[ti].combine = v; })} />
                {t.metrics.map((m, mi) => (
                  <MetricCard key={m.field_id} at={[pi, ti, mi]} name={names[m.field_id] ?? m.field_id} open={openField === m.field_id} onOpen={() => onOpen(openField === m.field_id ? null : m.field_id)} edit={edit} row={row} targets={targets} />
                ))}
                {t.metrics.length === 0 && <p className="rb-dim rb-empty">Drop a field here.</p>}
              </DropZone>
            ))}
            <DropZone className="rb-drop-new" accept={acceptsDrop} onDrop={dropOn({ newTheme: pi })}>+ theme · drop a field or a card</DropZone>
          </section>
        ))}
        <DropZone className="rb-col rb-col-new" accept={acceptsDrop} onDrop={dropOn({ newPillar: true })}>+ pillar<br />drop a field here</DropZone>
      </div>
      {drag?.kind === "metric" || drag?.kind === "rule" ? (
        <DropZone className="rb-bin" accept={(p) => p.kind === "metric" || p.kind === "rule"} onDrop={(p) => {
          if (p.kind === "metric") { edit.replace((x) => removeMetric(x, p.at)); onOpen(null); }
          else if (p.kind === "rule") edit.set((x) => { x.rules.splice(p.index, 1); });
        }}>Drop here to remove</DropZone>
      ) : null}
    </>
  );
}
