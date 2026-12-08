import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { errorDetail } from "../lib/barrier";
import type { ArgusFlow as Flow } from "../types";

/** The confirm panel of the Schema step: the four steps in one place, then `Start run`, which goes to the Monitor. */
export function ReviewAndStart({ flow, schemaName, onClose }: { flow: Flow; schemaName: string | null; onClose: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const startButton = useRef<HTMLButtonElement>(null);
  const starting = useRef(false); // one run per click, even before `busy` re-renders the button
  const kept = flow.files.filter((f) => f.state === "kept" && f.content_key);
  const settings = flow.settings;
  const mode = settings.overrides?.mode ?? settings.mode;

  useEffect(() => startButton.current?.focus(), []); // focus goes into the dialog, so Escape works at once

  async function start() {
    if (starting.current) return;
    starting.current = true;
    setBusy(true);
    setError("");
    try {
      const f = await api.startArgusFlow(flow.flow_id);
      window.location.hash = `#/argus/monitor/${encodeURIComponent(f.run_id ?? "")}`;
    } catch (e) {
      setError(errorDetail(e as Error));
      starting.current = false;
      setBusy(false);
    }
  }

  return (
    <section className="rs-panel" role="dialog" aria-label="Review and start" onKeyDown={(e) => e.key === "Escape" && onClose()}>
      <h2>Review and start</h2>
      <dl>
        <dt>Settings</dt><dd>{settings.profile ?? "Standard"} · mode {mode}</dd>
        <dt>Companies</dt><dd>{flow.companies.length}</dd>
        <dt>Documents</dt><dd>{kept.length}</dd>
        <dt>Schema</dt><dd>{schemaName ?? flow.schema_choice?.schema_id ?? "—"}{flow.schema_choice?.version ? ` v${flow.schema_choice.version}` : ""}</dd>
      </dl>
      {error && <p className="error-text" role="alert">{error}</p>}
      <div className="rs-actions">
        <button ref={startButton} type="button" disabled={busy} onClick={() => void start()}>Start run</button>
        <button type="button" className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </section>
  );
}
