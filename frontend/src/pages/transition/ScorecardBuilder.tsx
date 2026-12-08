import { ScreenHead } from "../../components/ScreenHead";
import { useEffect, useState } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMe } from "../../lib/reviewer";
import { workbench } from "../../lib/transitionWorkbench";
import {
  GROUP_NAMES, MISSING, NORMALISATIONS, RULE_TYPES, SCALES, bandsText, contributions, defaultRule, distribution, mapText, parseBands, parseMap,
  ruleSummary, scaleOf, slice6, templateDefinition, weightError,
  type CompanyResult, type Definition, type GroupSpec, type IndicatorSpec, type Rule, type Scorecard,
} from "../../lib/transitionScorecard";

const COMPUTED = ["abatement_on_l_or_m_tech_pct", "coverage_pct"];
const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/** Screen 5 (`#/transition/scorecard`): indicator rules in groups, within-group normalisation, company gates and the
 * rating scale, saved as versioned drafts an approver ratifies; a live bottom-up trace for any company. */
export function ScorecardBuilder() {
  const qc = useQueryClient();
  const canRatify = useMe()?.role === "approver";
  const cards = useQuery({ queryKey: ["transition", "scorecards"], queryFn: slice6.scorecards });
  const items = useQuery({ queryKey: ["transition", "indicators"], queryFn: slice6.indicators });
  const [pick, setPick] = useState<{ id: string | null; version: number | null } | null>(null);
  const [name, setName] = useState("Transition scorecard");
  const [def, setDef] = useState<Definition | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const card: Scorecard | undefined = cards.data?.find((c) => c.scorecard_id === pick?.id);
  const version = card?.versions.find((v) => v.version === pick?.version);

  // Open the newest scorecard's latest version, or a template when the project has none.
  useEffect(() => {
    if (pick || !cards.data || !items.data) return;
    const last = cards.data[cards.data.length - 1];
    if (last) {
      const v = last.versions[last.versions.length - 1];
      setPick({ id: last.scorecard_id, version: v.version });
      setName(last.name);
      setDef(v.definition);
    } else {
      setPick({ id: null, version: null });
      setDef(templateDefinition(items.data));
    }
  }, [cards.data, items.data, pick]);

  const open = (id: string, v: number) => {
    const c = cards.data?.find((x) => x.scorecard_id === id);
    const ver = c?.versions.find((x) => x.version === v);
    if (!c || !ver) return;
    setPick({ id, version: v });
    setName(c.name);
    setDef(ver.definition);
    setError(null);
    setNote(null);
  };

  const act = async (fn: () => Promise<{ id: string; version: number; note: string }>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const r = await fn();
      await qc.invalidateQueries({ queryKey: ["transition", "scorecards"] });
      const fresh = await qc.fetchQuery({ queryKey: ["transition", "scorecards"], queryFn: slice6.scorecards });
      const c = fresh.find((x) => x.scorecard_id === r.id);
      const v = c?.versions.find((x) => x.version === r.version);
      setPick({ id: r.id, version: r.version });
      if (v) setDef(v.definition);
      setNote(r.note);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const save = () => act(async () => {
    if (!def) throw new Error("nothing to save");
    if (!card) {
      const c = await slice6.createScorecard(name, def);
      return { id: c.scorecard_id, version: 1, note: "Saved as version 1 (✎ draft)." };
    }
    if (version?.status === "draft") {
      const v = await slice6.updateVersion(card.scorecard_id, version.version, name, def);
      return { id: card.scorecard_id, version: v.version, note: `Version ${v.version} saved (✎ draft).` };
    }
    const v = await slice6.newVersion(card.scorecard_id, name, def);
    return { id: card.scorecard_id, version: v.version, note: `Version ${version?.version} is ratified, so the change is saved as version ${v.version} (✎ draft).` };
  });
  const ratify = () => act(async () => {
    if (!card || !version) throw new Error("save the scorecard first");
    const v = await slice6.ratifyVersion(card.scorecard_id, version.version);
    return { id: card.scorecard_id, version: v.version, note: `Version ${v.version} ratified: Assessments & Rankings now runs on it.` };
  });

  const dirty = !!def && (!version || !same(def, version.definition) || name !== card?.name);
  const wErr = def ? weightError(def.groups) : null;
  const set = (patch: Partial<Definition>) => setDef((d) => (d ? { ...d, ...patch } : d));
  const setGroup = (i: number, g: GroupSpec) => set({ groups: def!.groups.map((x, j) => (j === i ? g : x)) });

  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Scorecard"]]} title="Scorecard" lead="Bottom-up company scores and letter ratings: indicator rules, groups and normalisation, company gates and the rating scale. Analysts save drafts; an approver ratifies the version assessments run on." />
      {(cards.isError || items.isError) && <p className="error-text" role="alert">{((cards.error ?? items.error) as Error).message}</p>}
      {!def && !cards.isError && <p className="muted" role="status">Loading…</p>}
      {def && (
        <>
          <section className="card ti-card ti-sc-bar" aria-label="Scorecard version">
            <label className="ti-field ti-grow">
              Name
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <div className="ti-versions" role="group" aria-label="Versions">
              {!card && <span className="ti-status proposed-tag">✎ Unsaved template</span>}
              {card?.versions.map((v) => (
                <button key={v.version} type="button" className={`ti-ver${v.version === pick?.version ? " on" : ""}`} aria-pressed={v.version === pick?.version} onClick={() => open(card.scorecard_id, v.version)}>
                  v{v.version} <span className={`ti-status ti-status-${v.status === "draft" ? "proposed proposed-tag" : "ratified"}`}>{v.status === "draft" ? "✎ Draft" : "Ratified"}</span>
                </button>
              ))}
              {(cards.data?.length ?? 0) > 1 && (
                <select aria-label="Scorecard" value={card?.scorecard_id ?? ""} onChange={(e) => { const c = cards.data!.find((x) => x.scorecard_id === e.target.value); if (c) open(c.scorecard_id, c.version); }}>
                  {cards.data!.map((c) => <option key={c.scorecard_id} value={c.scorecard_id}>{c.name}</option>)}
                </select>
              )}
            </div>
            <div className="ti-actions">
              <button type="button" disabled={busy || !dirty || !!wErr} onClick={save}>
                {version?.status === "ratified" ? `Save as v${(card?.versions.length ?? 0) + 1} draft` : "Save draft"}
              </button>
              {canRatify && version?.status === "draft" && (
                <button type="button" className="secondary" disabled={busy || dirty} title={dirty ? "Save the draft first" : undefined} onClick={ratify}>Ratify v{version.version}</button>
              )}
              {items.data && <button type="button" className="secondary" disabled={busy} onClick={() => setDef(templateDefinition(items.data))}>Reset to template</button>}
            </div>
            {wErr && <p className="error-text" role="alert">{wErr}</p>}
            {error && <p className="error-text" role="alert">{error}</p>}
            {note && <p className="muted" role="status">{note}</p>}
            {version?.status === "draft" && !canRatify && <p className="muted ti-sub">An approver ratifies this draft before assessments use it.</p>}
          </section>

          <h2 className="ti-layer">Layers 1 & 2 · Indicator rules, groups and normalisation</h2>
          <datalist id="ti-sc-ids">
            {items.data?.map((i) => <option key={i.id} value={i.id}>{i.identifier ?? i.question ?? i.id}</option>)}
            {COMPUTED.map((c) => <option key={c} value={c} />)}
          </datalist>
          {def.groups.map((g, i) => (
            <GroupCard key={i} g={g} total={def.groups.reduce((n, x) => n + x.weight, 0)} onChange={(x) => setGroup(i, x)}
              onRemove={def.groups.length > 1 ? () => set({ groups: def.groups.filter((_, j) => j !== i) }) : undefined} />
          ))}
          <button type="button" className="secondary ti-add-group" onClick={() => set({ groups: [...def.groups, { id: `G${def.groups.length + 1}`, weight: 0, normalisation: "pct_of_max", cap: null, indicators: [{ id: "", weight: 1, missing_policy: "score_0", rule: { type: "yes_no" } }] }] })}>
            + Add group
          </button>

          <h2 className="ti-layer">Layer 3 · Company gates and rating scale</h2>
          <section className="card ti-card ti-compare">
            <div>
              <label className="ti-field">
                Rating scale
                <select value={typeof def.rating_scale === "string" ? def.rating_scale : "custom"} onChange={(e) => set({ rating_scale: e.target.value === "custom" ? { ...SCALES["7_band"] } : (e.target.value as "7_band" | "5_band") })}>
                  <option value="7_band">Asset Manager 7-band (AAA … CCC)</option>
                  <option value="5_band">House 5-band (A+ … D)</option>
                  <option value="custom">Custom bands</option>
                </select>
              </label>
              <ScaleTable scale={def.rating_scale} onChange={(s) => set({ rating_scale: s })} />
            </div>
            <fieldset className="ti-gates">
              <legend>Company gates, applied after the composite</legend>
              {([
                ["redline_cap", `Any breached sector redline caps the letter at ${scaleOf(def.rating_scale).redline_cap_band ?? "—"}`],
                ["flag_penalty", "Each consistency flag −5 points (at most −20)"],
                ["divergence_tag", "Tag walk vs. talk divergence above 30 pp"],
                ["provisional", "Coverage below 50% makes the rating provisional"],
              ] as const).map(([k, label]) => (
                <label key={k} className="ti-check"><input type="checkbox" checked={def.gates[k]} onChange={(e) => set({ gates: { ...def.gates, [k]: e.target.checked } })} /> {label}</label>
              ))}
            </fieldset>
          </section>

          <Trace def={def} />
        </>
      )}
    </div>
  );
}

function GroupCard({ g, total, onChange, onRemove }: { g: GroupSpec; total: number; onChange: (g: GroupSpec) => void; onRemove?: () => void }) {
  const setInd = (i: number, x: IndicatorSpec) => onChange({ ...g, indicators: g.indicators.map((y, j) => (j === i ? x : y)) });
  return (
    <section className="card ti-card" aria-label={`Group ${g.id}`}>
      <div className="ti-group-head">
        <label className="ti-field">Group id<input className="ti-num" value={g.id} onChange={(e) => onChange({ ...g, id: e.target.value })} /></label>
        <span className="ti-group-name">{GROUP_NAMES[g.id] ?? ""}</span>
        <label className="ti-field">Weight %<input type="number" className="ti-num" value={g.weight} onChange={(e) => onChange({ ...g, weight: Number(e.target.value) })} /></label>
        <label className="ti-field">
          Normalisation
          <select value={g.normalisation} onChange={(e) => onChange({ ...g, normalisation: e.target.value as GroupSpec["normalisation"] })}>
            {NORMALISATIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label className="ti-check">
          <input type="checkbox" checked={!!g.cap} onChange={(e) => onChange({ ...g, cap: e.target.checked ? { when: { op: "gt", args: [{ ref: "abatement_on_l_or_m_tech_pct" }, { const: 50 }] }, cap: 45 } : null })} /> Conditional cap
        </label>
        <span className="muted ti-sub">{total ? `${Math.round((g.weight / total) * 1000) / 10}% of composite` : ""}</span>
        {onRemove && <button type="button" className="link-button ti-remove" onClick={onRemove}>Remove group</button>}
      </div>
      {g.cap && (
        <div className="ti-cap-row">
          <label className="ti-field ti-grow">IF (condition, JSON AST)<JsonInput value={g.cap.when} onChange={(when) => onChange({ ...g, cap: { ...g.cap!, when } })} /></label>
          <label className="ti-field">THEN cap at<input type="number" className="ti-num" value={g.cap.cap} onChange={(e) => onChange({ ...g, cap: { ...g.cap!, cap: Number(e.target.value) } })} /></label>
        </div>
      )}
      <details className="ti-sc-inds">
      <summary>{g.indicators.length} indicator{g.indicators.length === 1 ? "" : "s"} · {[...new Set(g.indicators.map((x) => RULE_TYPES.find(([v]) => v === x.rule.type)?.[1]))].join(", ")}</summary>
      <div className="table-wrap">
        <table className="data-table ti-sc-table">
          <thead><tr><th>Indicator</th><th>Weight</th><th>Missing data</th><th>Rule</th><th /></tr></thead>
          <tbody>
            {g.indicators.map((x, i) => (
              <tr key={i}>
                <td><input list="ti-sc-ids" aria-label="Indicator id" className="mono" value={x.id} onChange={(e) => setInd(i, { ...x, id: e.target.value })} /></td>
                <td><input type="number" aria-label="Indicator weight" className="ti-num" value={x.weight} onChange={(e) => setInd(i, { ...x, weight: Number(e.target.value) })} /></td>
                <td>
                  <select aria-label="Missing-data policy" value={x.missing_policy} onChange={(e) => setInd(i, { ...x, missing_policy: e.target.value as IndicatorSpec["missing_policy"] })}>
                    {MISSING.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                  </select>
                </td>
                <td><RuleEditor rule={x.rule} onChange={(rule) => setInd(i, { ...x, rule })} /></td>
                <td>{g.indicators.length > 1 && <button type="button" className="link-button" aria-label={`Remove ${x.id}`} onClick={() => onChange({ ...g, indicators: g.indicators.filter((_, j) => j !== i) })}>×</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="link-button" onClick={() => onChange({ ...g, indicators: [...g.indicators, { id: "", weight: 1, missing_policy: "score_0", rule: { type: "yes_no" } }] })}>+ Add indicator</button>
      </details>
    </section>
  );
}

function RuleEditor({ rule, onChange }: { rule: Rule; onChange: (r: Rule) => void }) {
  return (
    <div className="ti-rule">
      <select aria-label="Rule type" value={rule.type} onChange={(e) => onChange(defaultRule(e.target.value as Rule["type"]))}>
        {RULE_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
      {rule.type === "yes_no" && <span className="muted ti-sub">YES → 1 · NO → 0 · N/A is missing</span>}
      {rule.type === "scale" && <TextLines aria="Scale bands, one per line: op value → score" value={bandsText(rule.bands)} canon={(t) => bandsText(parseBands(t))} onText={(t) => { const bands = parseBands(t); if (bands.length) onChange({ ...rule, bands }); }} />}
      {rule.type === "enum" && <TextLines aria="Category scores, one per line: value = score" value={mapText(rule.map)} canon={(t) => mapText(parseMap(t))} onText={(t) => { const map = parseMap(t); if (Object.keys(map).length) onChange({ ...rule, map }); }} />}
      {rule.type === "conditional" && <JsonInput value={rule.ast} onChange={(ast) => onChange({ ...rule, ast })} />}
    </div>
  );
}

/** A textarea that keeps what is typed and hands on each parse. */
/** Text the person is typing stays as typed; a value changed from outside (another row after a removal, another
 * version, the template) replaces it. `canon` turns typed text into the value it stands for. */
function useOwnText(value: string, canon: (t: string) => string) {
  const [text, setText] = useState(value);
  useEffect(() => {
    setText((t) => (canon(t) === value ? t : value));
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only an outside change of value resets the text
  }, [value]);
  return [text, setText] as const;
}

function TextLines({ value, onText, aria, canon }: { value: string; onText: (t: string) => void; aria: string; canon: (t: string) => string }) {
  const [text, setText] = useOwnText(value, canon);
  return <textarea aria-label={aria} title={aria} className="mono ti-lines" rows={Math.max(2, text.split("\n").length)} value={text} onChange={(e) => { setText(e.target.value); onText(e.target.value); }} />;
}

/** A D5 AST as JSON text; it is handed on only while it parses. */
function JsonInput({ value, onChange }: { value: unknown; onChange: (v: unknown) => void }) {
  const [text, setText] = useOwnText(JSON.stringify(value), (t) => { try { return JSON.stringify(JSON.parse(t)); } catch { return t; } });
  const [bad, setBad] = useState(false);
  return (
    <>
      <textarea aria-label="Condition (JSON AST)" className="mono ti-lines" rows={2} value={text} onChange={(e) => {
        setText(e.target.value);
        try { onChange(JSON.parse(e.target.value)); setBad(false); } catch { setBad(true); }
      }} />
      {bad && <span className="error-text ti-sub">Not valid JSON yet; the last valid condition is kept.</span>}
    </>
  );
}

function ScaleTable({ scale, onChange }: { scale: Definition["rating_scale"]; onChange: (s: Definition["rating_scale"]) => void }) {
  const s = scaleOf(scale);
  const custom = typeof scale !== "string";
  const setBand = (i: number, patch: Partial<(typeof s.bands)[number]>) =>
    onChange({ bands: s.bands.map((b, j) => (j === i ? { ...b, ...patch } : b)), redline_cap_band: s.redline_cap_band });
  return (
    <table className="data-table ti-scale">
      <thead><tr><th>Letter</th><th>Composite ≥</th><th>StewardIQ grade</th></tr></thead>
      <tbody>
        {s.bands.map((b, i) => (
          <tr key={i}>
            <td className="mono">{custom ? <input className="ti-num" aria-label="Band letter" value={b.letter} onChange={(e) => setBand(i, { letter: e.target.value })} /> : b.letter}</td>
            <td className="mono">{custom ? <input type="number" className="ti-num" aria-label="Band lower bound" value={b.min ?? ""} onChange={(e) => setBand(i, { min: e.target.value === "" ? null : Number(e.target.value) })} /> : (b.min ?? "below")}</td>
            <td className="mono">{custom ? <select aria-label="StewardIQ grade" value={b.stewardiq_grade} onChange={(e) => setBand(i, { stewardiq_grade: e.target.value })}>{["A", "B", "C", "D", "E", "F"].map((x) => <option key={x}>{x}</option>)}</select> : b.stewardiq_grade}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The project's companies with the indicator answers they carry (stored inputs, else Argus values). */
async function companyValues(): Promise<{ refs: { ref: string; company: string }[]; values: Record<string, Record<string, unknown>> }> {
  const a = await workbench.analysis();
  const details = await Promise.all(a.companies.map((c) => workbench.company(c.issuer_ref)));
  const values: Record<string, Record<string, unknown>> = {};
  for (const d of details) {
    values[d.issuer_ref] = Object.fromEntries(d.walk_talk_indicators.filter((i) => i.answer != null).map((i) => [i.id, i.answer]));
  }
  return { refs: a.companies.map((c) => ({ ref: c.issuer_ref, company: c.company })), values };
}

/** Live bottom-up calculation trace (Screen 5, step 4): the unsaved definition previewed over every company. */
function Trace({ def: live }: { def: Definition }) {
  const [def, setDef] = useState(live);
  useEffect(() => {
    const t = setTimeout(() => setDef(live), 400); // one preview per pause in typing, not per keystroke
    return () => clearTimeout(t);
  }, [live]);
  const data = useQuery({ queryKey: ["transition", "trace-values"], queryFn: companyValues });
  const preview = useQuery({
    queryKey: ["transition", "preview", JSON.stringify(def), data.dataUpdatedAt],
    queryFn: () => slice6.preview(def, data.data!.values),
    enabled: !!data.data && data.data.refs.length > 0,
    placeholderData: keepPreviousData,
  });
  const [ref, setRef] = useState<string | null>(null);
  const shown = ref ?? data.data?.refs[0]?.ref ?? null;
  const result: CompanyResult | undefined = shown ? preview.data?.companies[shown] : undefined;
  const letters = scaleOf(def.rating_scale).bands.map((b) => b.letter);
  const dist = distribution(letters, Object.values(preview.data?.companies ?? {}).map((c) => c.letter_rating));
  const most = Math.max(1, ...dist.map((d) => d.count));
  return (
    <section className="card ti-card" aria-labelledby="ti-trace">
      <h2 id="ti-trace">Live bottom-up calculation trace</h2>
      {data.isError && <p className="error-text" role="alert">{(data.error as Error).message}</p>}
      {data.data?.refs.length === 0 && <p className="muted">No company has inputs yet; enter them on a company page or extract them in Argus.</p>}
      {preview.isError && <p className="error-text" role="alert">{(preview.error as Error).message}</p>}
      {data.data && data.data.refs.length > 0 && (
        <>
          <label className="ti-check">
            Company
            <select value={shown ?? ""} onChange={(e) => setRef(e.target.value)}>
              {data.data.refs.map((c) => <option key={c.ref} value={c.ref}>{c.company}</option>)}
            </select>
          </label>
          {result && <TraceTable def={def} result={result} values={data.data.values[shown!] ?? {}} />}
          <h3 className="ti-sub-h">Universe rating distribution</h3>
          <ul className="ti-dist" aria-label="Universe rating distribution">
            {dist.map((d) => (
              <li key={d.letter}>
                <span className="mono ti-dist-letter">{d.letter}</span>
                <span className="ti-dist-bar" style={{ width: `${(d.count / most) * 100}%` }} aria-hidden="true" />
                <span className="mono muted">{d.count}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function TraceTable({ def, result, values }: { def: Definition; result: CompanyResult; values: Record<string, unknown> }) {
  const parts = contributions(def, result);
  const [shown, setShown] = useState<string[]>([]);
  const fmt = (v: unknown) => (v == null ? "—" : typeof v === "boolean" ? (v ? "YES" : "NO") : String(v));
  return (
    <>
      <div className="table-wrap">
        <table className="data-table ti-trace">
          <thead><tr><th>Indicator</th><th>Raw value</th><th>Rule</th><th>Rule output</th></tr></thead>
          {def.groups.map((g) => {
            const gr = result.groups[g.id];
            return (
              <tbody key={g.id}>
                <tr className="ti-trace-group">
                  <th colSpan={2}>
                    <button type="button" className="link-button" aria-expanded={shown.includes(g.id)} onClick={() => setShown(shown.includes(g.id) ? shown.filter((x) => x !== g.id) : [...shown, g.id])}>
                      {shown.includes(g.id) ? "▾" : "▸"} {g.id}{GROUP_NAMES[g.id] ? ` · ${GROUP_NAMES[g.id]}` : ""} ({g.indicators.length})
                    </button>
                  </th>
                  <th>{NORMALISATIONS.find(([v]) => v === g.normalisation)?.[1]}{g.cap ? ` · cap ${g.cap.cap}` : ""}</th>
                  <th className="mono">score {gr?.score ?? "—"} × {g.weight}% → {parts[g.id] ?? "—"}</th>
                </tr>
                {shown.includes(g.id) && g.indicators.map((x) => (
                  <tr key={x.id}>
                    <td className="mono">{x.id}</td>
                    <td className="mono">{fmt(x.rule.type === "conditional" ? "—" : values[x.id])}</td>
                    <td className="ti-sub">{ruleSummary(x.rule)}</td>
                    <td className="mono">{gr?.indicators[x.id]?.output == null ? `missing (${MISSING.find(([v]) => v === x.missing_policy)?.[1]})` : gr.indicators[x.id].output}</td>
                  </tr>
                ))}
              </tbody>
            );
          })}
        </table>
      </div>
      <div className="ti-final" aria-label="Final score">
        <div><span className="stat-label">Composite after gates</span><span className="ti-figure">{result.composite ?? "—"}</span></div>
        <div><span className="stat-label">Letter rating</span><span className="ti-figure" data-testid="trace-letter">{result.letter_rating ?? "—"}</span></div>
        <div><span className="stat-label">StewardIQ grade</span><span className="ti-figure ti-figure-sm">{result.stewardiq_grade ?? "—"}</span></div>
        <div className="ti-tags">
          {result.tags.map((t) => <span key={t} className="ti-status">{t.replace(/_/g, " ")}</span>)}
          {result.provisional && <span className="ti-status">provisional (coverage &lt; 50%)</span>}
        </div>
      </div>
    </>
  );
}
