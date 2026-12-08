import "../components/radar.css";
import "../styles/rdLabOverview.css";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import { RdLabHead } from "../components/RdLabHead";
import { RadarChart } from "../components/RadarChart";
import { RunProgress } from "../components/RunProgress";
import { ThemePanel } from "../components/ThemePanel";
import { UniversePicker } from "../components/UniversePicker";
import { activatable } from "../lib/activatable";
import { countBy, filterThemes, FLAGS, flagLabel, historyText, one, sourceMixText, statusGroup, statusLabel, STATUSES, type StatusGroup } from "../lib/radar";
import { errorDetail } from "../lib/themeLayers";
import { intervalError, SCHEDULE_SAVED } from "../lib/emergingThemes";
import { useRadar } from "../lib/useRadar";
import type { EmergingThemesScheduleConfig, RadarFlag } from "../types";

interface Props {
  onNavigate?: (tab: "taxonomy" | "theme") => void;
  /** `#/emergingThemes/<radar_id>` opens with that theme selected. */
  radarId?: string | null;
}

function toggled<T>(set: Set<T>, value: T): Set<T> {
  const next = new Set(set);
  if (!next.delete(value)) next.add(value);
  return next;
}

/** `#/emergingThemes`, the Theme Radar (spec theme-radar-screen): every theme of the last six scans with its flag. */
export function EmergingThemesDetector({ onNavigate, radarId = null }: Props = {}) {
  const [universePath, setUniversePath] = useState<string | null>(null);
  const [companyCount, setCompanyCount] = useState(0);
  const [runId, setRunId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scheduleError, setScheduleError] = useState<string | null>(null);
  const [schedule, setSchedule] = useState<EmergingThemesScheduleConfig | null>(null);
  const [scheduleStatus, setScheduleStatus] = useState<{ ok: boolean; text: string } | null>(null);

  const radar = useRadar();
  const [selectedId, setSelectedId] = useState<string | null>(radarId);
  const [flags, setFlags] = useState<Set<RadarFlag>>(new Set());
  const [statuses, setStatuses] = useState<Set<StatusGroup>>(new Set());
  const themes = radar.data?.themes ?? [];
  const shown = filterThemes(themes, flags, statuses);
  const flagCounts = countBy(themes, (t) => t.flag);
  const statusCounts = countBy(themes, (t) => statusGroup(t.status));
  const selected = themes.find((t) => t.radar_id === selectedId) ?? null;

  // `#/emergingThemes/<radar_id>` selects that theme, also when the address changes while the page stays open.
  useEffect(() => setSelectedId(radarId), [radarId]);

  useEffect(() => {
    api.getEmergingThemesSchedule().then(
      (s) => setSchedule(s),
      (e) => setScheduleError(`The schedule could not be loaded: ${errorDetail(e)}`),
    );
  }, []);

  async function runNow() {
    if (!universePath) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.startEmergingThemesRun({ universe_path: universePath });
      setRunId(res.run_id);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function saveSchedule() {
    if (!schedule) return;
    const invalid = intervalError(schedule.interval_hours);
    if (invalid) return setScheduleStatus({ ok: false, text: invalid });
    setBusy(true);
    setScheduleStatus(null);
    try {
      const saved = await api.updateEmergingThemesSchedule(schedule);
      setSchedule(saved);
      setScheduleStatus({ ok: true, text: SCHEDULE_SAVED });
    } catch (err) {
      setScheduleStatus({ ok: false, text: (err as Error).message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="page scr-page">
      <RdLabHead title="Theme Radar" purpose="Themes companies are starting to put money behind, across your last six scans. A theme keeps one id from scan to scan; its flag compares its share of mentions with its own last four scans." />

      <div className="radar-layout" data-open={selected ? "" : undefined}>
        <section className="card radar-card">
          <div className="radar-head">
            <h2>Themes on the radar</h2>
            <button className="secondary" onClick={() => radar.refetch()} disabled={radar.isFetching}>Refresh</button>
          </div>
          {radar.isError ? (
            <p className="error-text" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>
          ) : radar.isPending ? (
            <p className="muted" role="status">Loading the radar…</p>
          ) : themes.length === 0 ? (
            <p className="muted">No themes yet. Run a scan below, or turn on the automatic schedule.</p>
          ) : (
            <>
              <div className="radar-filters">
                <div role="group" aria-label="Flag">
                  <span className="radar-group-name" aria-hidden="true">Flag</span>
                  {FLAGS.map((f) => (
                    <button key={f.id} data-flag={f.id} aria-pressed={flags.has(f.id)} onClick={() => setFlags(toggled(flags, f.id))}>
                      {f.label} <span className="radar-count">{flagCounts[f.id] ?? 0}</span>
                    </button>
                  ))}
                </div>
                <div role="group" aria-label="Status">
                  <span className="radar-group-name" aria-hidden="true">Status</span>
                  {STATUSES.map((s) => (
                    <button key={s.id} data-status={s.id} aria-pressed={statuses.has(s.id)} onClick={() => setStatuses(toggled(statuses, s.id))}>
                      {s.label} <span className="radar-count">{statusCounts[s.id] ?? 0}</span>
                    </button>
                  ))}
                </div>
              </div>
              {shown.length === 0 ? (
                <p className="muted">No theme matches these filters.</p>
              ) : (
                <>
                  <RadarChart themes={shown} selectedId={selectedId} onSelect={setSelectedId} />
                  <div className="radar-table-wrap">
                    <table className="data-table radar-table" aria-label="Themes on the radar">
                      <thead>
                        <tr><th>Theme</th><th>Flag</th><th>Last 6 scans</th><th>Burst</th><th>Sources</th><th>Companies</th><th>Status</th></tr>
                      </thead>
                      <tbody>
                        {shown.map((t) => (
                          <tr key={t.radar_id} data-radar-id={t.radar_id} data-selected={t.radar_id === selectedId || undefined} className="clickable-row" {...activatable(() => setSelectedId(t.radar_id))}>
                            <td>{t.label}</td>
                            <td><span className="radar-flag" data-tone={t.flag}>{flagLabel(t.flag)}</span></td>
                            <td className="mono radar-history">{historyText(t)}</td>
                            <td className="mono">{one(t.burst)}</td>
                            <td className="mono muted">{sourceMixText(t.source_mix)}</td>
                            <td className="mono">{t.company_count}</td>
                            <td className={statusGroup(t.status) === "review" ? "radar-review" : "muted"}>{statusLabel(t.status)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </>
          )}
        </section>
        {selected && (
          <ThemePanel key={selected.radar_id} theme={selected} universePath={universePath} onClose={() => setSelectedId(null)} onDecided={() => radar.refetch()} onNavigate={onNavigate} />
        )}
      </div>

      <section className="card radar-form">
        <h2>Run a scan now</h2>
        <UniversePicker
          onResolved={(path, count) => {
            setUniversePath(path);
            setCompanyCount(count);
          }}
        />
        <button onClick={runNow} disabled={busy || !universePath}>
          Scan for emerging themes across {companyCount ? `${companyCount} companies` : "your companies (upload them first)"}
        </button>
        {error && <p className="error-text" role="alert">{error}</p>}
        {runId && <RunProgress runId={runId} runType="emerging_themes" onFinish={() => radar.refetch()} />}
      </section>

      {scheduleError && !schedule && (
        <section className="card radar-form">
          <h2>Automatic schedule</h2>
          <p className="error-text" role="alert">{scheduleError}</p>
        </section>
      )}
      {schedule && (
        <section className="card radar-form">
          <h2>Automatic schedule</h2>
          <label className="checkbox-label">
            <input
              type="checkbox"
              checked={schedule.enabled}
              onChange={(e) => setSchedule({ ...schedule, enabled: e.target.checked })}
            />
            Enabled
          </label>
          <label className="field-label">
            Interval (hours)
            <input
              type="number"
              min={1}
              aria-invalid={scheduleStatus?.ok === false || undefined}
              aria-describedby={scheduleStatus ? "et-schedule-status" : undefined}
              value={schedule.interval_hours}
              onChange={(e) => setSchedule({ ...schedule, interval_hours: Number(e.target.value) })}
            />
          </label>
          <label className="field-label">
            Universe path (server-side, from an upload above)
            <input
              value={schedule.universe_path ?? ""}
              onChange={(e) => setSchedule({ ...schedule, universe_path: e.target.value })}
              placeholder={universePath ?? "runs/_universes/your_file.csv"}
            />
          </label>
          <button onClick={saveSchedule} disabled={busy}>
            Save schedule
          </button>
          {scheduleStatus && (
            <p id="et-schedule-status" className={scheduleStatus.ok ? "status-text" : "error-text"} role={scheduleStatus.ok ? "status" : "alert"}>
              {scheduleStatus.text}
            </p>
          )}
          {schedule.last_run_id && <p className="muted">Last scheduled run: {schedule.last_run_id}</p>}
        </section>
      )}
    </div>
  );
}
