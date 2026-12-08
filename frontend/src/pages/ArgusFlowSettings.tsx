import { useEffect, useState } from "react";
import { api } from "../api/client";
import { NO_OVERRIDES, effectiveSettings, modePatch, nextOverrides, pickedProfile, sameOverrides } from "../lib/argusProfiles";
import type { ModelRole } from "../lib/runTrace";
import type { ArgusFlow as Flow, ArgusProfile, ArgusProfileOverrides, StepSettings } from "../types";

/** One setting: its label and line on the left, the control on the right. */
function Row({ id, label, line, children }: { id: string; label: string; line: string; children: React.ReactNode }) {
  return (
    <div className="set-row">
      <div>
        <label htmlFor={id}>{label}</label>
        <p>{line}</p>
      </div>
      {children}
    </div>
  );
}

/** `#/argus/<flow_id>/settings`: what a run uses (profile, mode, passages, cost limit, run review) and the model of each stage.
 * Every change is saved on the flow at once, as step 3 saved it. */
export function ArgusFlowSettings({ flow, busy, act }: { flow: Flow; busy: boolean; act: (fn: () => Promise<Flow | void>) => void }) {
  const id = flow.flow_id;
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  const [roles, setRoles] = useState<ModelRole[] | null>(null);
  const [rolesFailed, setRolesFailed] = useState(false);
  const [overrides, setOverrides] = useState<ArgusProfileOverrides>(flow.settings.overrides ?? NO_OVERRIDES);
  const [passages, setPassages] = useState<string | null>(null); // typed, saved when the field is left
  const [cost, setCost] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    api.listArgusProfiles().then(setProfiles, () => setProfiles(null));
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => setModes(null));
    api.listModelRoles().then(setRoles, () => setRolesFailed(true));
  }, []);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(null);
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const picked = profiles ? pickedProfile(profiles, flow.settings.profile) : undefined;
  const now = picked ? effectiveSettings(picked.settings, overrides) : null;
  const choice = (name: string, o: ArgusProfileOverrides) => ({ ...flow.settings, profile: name, overrides: o });
  const save = (o: ArgusProfileOverrides) => {
    setOverrides(o);
    if (picked && (flow.settings.profile !== picked.name || !sameOverrides(flow.settings.overrides, o))) act(() => api.patchArgusFlow(id, { settings: choice(picked.name, o) }));
  };
  const change = (patch: Parameters<typeof nextOverrides>[2]) => picked && save(nextOverrides(picked.settings, overrides, patch));
  const number = (text: string | null, min: number, max: number): number | null => {
    const n = Number(text);
    return text !== null && text.trim() !== "" && Number.isFinite(n) && n >= min && n <= max ? n : null;
  };
  const role = roles?.find((r) => r.role === open);

  return (
    <div className={`set-wrap${role ? " set-wrap-open" : ""}`}>
      <div className="set-main">
        <section className="set-section" aria-labelledby="set-run">
          <h2 id="set-run">Run</h2>
          <p className="set-lead">What every company in this run is read with.</p>
          {!picked || !now ? (
            <p className="set-empty" role="status">{profiles === null ? "Loading the settings…" : "No settings profile found."}</p>
          ) : (
            <div className="set-box">
              <Row id="set-profile" label="Profile" line="A saved set of settings; changes below apply to this run only.">
                <select id="set-profile" value={picked.name} disabled={busy} onChange={(e) => { setOverrides(NO_OVERRIDES); act(() => api.patchArgusFlow(id, { settings: choice(e.target.value, NO_OVERRIDES) })); }}>
                  {(profiles ?? []).map((p) => <option key={p.name} value={p.name}>{p.default ? `${p.name} (default)` : p.name}</option>)}
                </select>
              </Row>
              <Row id="set-mode" label="Mode" line="How thorough the reading and checking is.">
                <select id="set-mode" className="set-mode" value={now.mode} disabled={busy} onChange={(e) => change(modePatch(e.target.value as typeof now.mode, modes))}>
                  <option value="cheap">cheap</option>
                  <option value="normal">normal</option>
                  <option value="max">max</option>
                </select>
              </Row>
              <Row id="set-passages" label="Passages per field" line="Passages each field's extractor sees, 1 to 50.">
                <input id="set-passages" type="number" min={1} max={50} value={passages ?? now.passages_per_field} disabled={busy} onChange={(e) => setPassages(e.target.value)}
                  onBlur={() => { const n = number(passages, 1, 50); setPassages(null); if (n !== null) change({ passages_per_field: n }); }} />
              </Row>
              <Row id="set-cost" label="Cost limit" line="No new company starts once the run has cost this many USD.">
                <input id="set-cost" type="number" min={0.01} step={1} value={cost ?? now.cost_limit_usd} disabled={busy} onChange={(e) => setCost(e.target.value)}
                  onBlur={() => { const n = number(cost, 0.01, 100000); setCost(null); if (n !== null) change({ cost_limit_usd: n }); }} />
              </Row>
              <Row id="set-review" label="Run review" line="Review the whole run when it ends.">
                <input id="set-review" type="checkbox" checked={now.run_review} disabled={busy} onChange={(e) => change({ run_review: e.target.checked })} />
              </Row>
            </div>
          )}
        </section>
        <section className="set-section" aria-labelledby="set-pipe">
          <h2 id="set-pipe">Pipeline</h2>
          <p className="set-lead">The model each stage of a run uses. Choose a row for what it does.</p>
          {rolesFailed && <p className="set-empty" role="status">The model roles are not available.</p>}
          {!roles && !rolesFailed && <p className="set-empty" role="status">Loading…</p>}
          {roles && (
            <div className="set-box">
              {roles.map((r) => (
                <div key={r.role} className={`set-row set-pipe${open === r.role ? " on" : ""}`} onClick={() => setOpen(open === r.role ? null : r.role)}>
                  <button type="button" className="set-pick" aria-expanded={open === r.role} onClick={(e) => { e.stopPropagation(); setOpen(open === r.role ? null : r.role); }}>
                    <b>{r.stage}</b>
                    <span>{r.role} · {r.inputs}</span>
                  </button>
                  {r.role === "extractor" && picked && now ? (
                    <input type="text" aria-label="Extractor model" className="mono" value={overrides.model ?? ""} placeholder={r.default} disabled={busy}
                      onClick={(e) => e.stopPropagation()}
                      onChange={(e) => setOverrides({ ...overrides, model: e.target.value.trim() ? e.target.value : null })}
                      onBlur={() => change({ model: overrides.model })} />
                  ) : <span className="mono">{r.default}</span>}
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
      {role && (
        <aside className="set-panel" aria-label={`Model role: ${role.role}`}>
          <div className="set-panel-head">
            <h2>{role.role}</h2>
            <button type="button" className="secondary" onClick={() => setOpen(null)}>Close</button>
          </div>
          <dl>
            <dt>role</dt><dd>{role.role}</dd>
            <dt>stage</dt><dd>{role.stage}</dd>
            <dt>default</dt><dd className="mono">{role.default}</dd>
            <dt>inputs</dt><dd>{role.inputs}</dd>
            {role.independent_of.length > 0 && <><dt>independent of</dt><dd>{role.independent_of.join(", ")}</dd></>}
            <dt>note</dt><dd>{role.note}</dd>
          </dl>
        </aside>
      )}
    </div>
  );
}
