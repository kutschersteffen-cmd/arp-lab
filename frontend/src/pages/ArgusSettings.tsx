import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { ArgusProfileFields } from "../components/ArgusProfileFields";
import { errorDetail } from "../lib/barrier";
import { SECTIONS, copyName, usageLine } from "../lib/argusProfiles";
import { listAllRuns } from "../lib/poll";
import type { ArgusProfile, ArgusProfileSettings, RunManifest, StepSettings } from "../types";

const same = (a: ArgusProfileSettings, b: ArgusProfileSettings) => JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort());

/** #/argus/settings: the named settings profiles that step 3 offers, one of them the default. */
export function ArgusSettings() {
  const [profiles, setProfiles] = useState<ArgusProfile[] | null>(null);
  const [runs, setRuns] = useState<RunManifest[]>([]);
  const [modes, setModes] = useState<Record<string, StepSettings> | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [draft, setDraft] = useState<ArgusProfileSettings | null>(null);
  const [copyAs, setCopyAs] = useState<string | null>(null);
  const [canEdit, setCanEdit] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  const load = useCallback(async (select?: string) => {
    const list = await api.listArgusProfiles();
    setProfiles(list);
    const pick = list.find((p) => p.name === select) ?? list.find((p) => p.default) ?? list[0];
    setName(pick.name);
    setDraft(pick.settings);
  }, []);
  useEffect(() => {
    load().catch((e: Error) => setError(errorDetail(e)));
    api.getExtractionPipeline("custom").then((p) => setModes(p.modes), () => setModes(null)); // the quality presets a quality change fills in
    api.getMe().then((m) => setCanEdit(m.role !== "viewer"), () => setCanEdit(false));
    listAllRuns().then(setRuns, () => setRuns([])); // the usage counts are a nicety: without runs they read 0
  }, [load]);

  const current = profiles?.find((p) => p.name === name);
  const act = async (fn: () => Promise<void>) => {
    setBusy(true);
    setError("");
    setSaved(false);
    try {
      await fn();
    } catch (e) {
      setError(errorDetail(e as Error));
    } finally {
      setBusy(false);
    }
  };
  const choose = (p: ArgusProfile) => {
    setName(p.name);
    setDraft(p.settings);
    setCopyAs(null);
    setError("");
    setSaved(false);
  };

  return (
    <div className="page hub argus-settings-page">
      <h1>Extraction settings</h1>
      <p className="help-text">Named sets of settings for an extraction. Step 3 offers them in a select; the default one is chosen at first.</p>
      {error && <p className="error-text" role="alert">{error}</p>}
      {profiles === null && !error && <p className="muted">Loading the profiles…</p>}
      {profiles && current && draft && (
        <div className="argus-profiles">
          <section className="card" aria-label="Profiles">
            <h2>Profiles</h2>
            <ul className="argus-profile-list">
              {profiles.map((p) => (
                <li key={p.name}>
                  <button type="button" className="link-button" aria-current={p.name === name ? "true" : undefined} onClick={() => choose(p)}>
                    {p.name}
                  </button>
                  <span className="muted">{usageLine(p, runs)}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="card" aria-label={`Settings of ${current.name}`}>
            <h2>{current.name}</h2>
            <div className="argus-settings-body">
              {SECTIONS.map((s) => (
                <fieldset key={s.title} className="argus-profile-section">
                  <legend>{s.title}</legend>
                  <ArgusProfileFields modes={modes} value={draft} keys={s.keys} prefix="profile" disabled={busy || !canEdit} onChange={(patch) => { setSaved(false); setDraft({ ...draft, ...patch }); }} />
                </fieldset>
              ))}
            </div>
            <div className="row-actions">
              <button type="button" className="secondary" disabled={busy || !canEdit} onClick={() => setCopyAs(copyName(current.name, profiles.map((p) => p.name)))}>
                Duplicate
              </button>
              <button type="button" className="secondary" disabled={busy || !canEdit || current.default}
                onClick={() => void act(async () => { await api.makeArgusProfileDefault(current.name); await load(current.name); })}>
                Make default
              </button>
              <button type="button" disabled={busy || !canEdit || same(draft, current.settings)}
                onClick={() => void act(async () => { await api.updateArgusProfile(current.name, draft); await load(current.name); setSaved(true); })}>
                Save
              </button>
              <button type="button" className="secondary" disabled={busy || !canEdit || current.default}
                title={current.default ? "Make another profile the default first." : undefined}
                onClick={() => {
                  if (!window.confirm(`Delete the profile ${current.name}? Runs that used it keep their settings.`)) return;
                  void act(async () => { await api.deleteArgusProfile(current.name); await load(); });
                }}>
                Delete
              </button>
              {saved && <span className="muted" role="status">Saved.</span>}
            </div>
            {copyAs !== null && (
              <form
                className="row-actions"
                onSubmit={(e) => {
                  e.preventDefault();
                  void act(async () => { const made = await api.createArgusProfile(copyAs.trim(), draft); setCopyAs(null); await load(made.name); });
                }}
              >
                <label className="field-label">
                  Name of the copy
                  <input type="text" value={copyAs} maxLength={60} onChange={(e) => setCopyAs(e.target.value)} />
                </label>
                <button type="submit" disabled={busy || !copyAs.trim() || copyAs.includes("/")}>Create profile</button>
                <button type="button" className="secondary" onClick={() => setCopyAs(null)}>Cancel</button>
              </form>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
