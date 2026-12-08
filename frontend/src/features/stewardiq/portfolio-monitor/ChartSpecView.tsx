import { useState } from "react";
import { formatPct, formatValue, type ChartSpec } from "./format";

/** One PortfolioChartSpec as horizontal bars, with the CLI command that rebuilds it. */
export function ChartSpecView({ spec }: { spec: ChartSpec }) {
  const rows = spec.data ?? [];
  const max = Math.max(1e-9, ...rows.map((r) => Math.abs(r.value)));
  const [copied, setCopied] = useState(false);
  const copy = (cmd: string) => {
    void navigator.clipboard?.writeText(cmd).then(() => setCopied(true));
  };
  return (
    <section className="card pm-chart" aria-label={spec.title}>
      <h3>{spec.title}</h3>
      <p className="muted pm-chart-sub">{spec.subtitle}</p>
      {rows.length === 0 ? (
        <p className="muted">No data for this selection.</p>
      ) : (
        <ul className="pm-bars">
          {rows.map((r, n) => (
            <li key={`${n}-${r.label}`}>
              <div className="pm-bar-head">
                <span className="pm-bar-label">{r.label}</span>
                <span className="pm-bar-value">
                  {formatValue(r.value, spec.unit)}
                  {r.cumulative_pct !== undefined && r.cumulative_pct !== null ? ` · ${formatPct(r.cumulative_pct)} cum.` : ""}
                </span>
              </div>
              <div className="pm-bar-track">
                <div className="pm-bar-fill" style={{ width: `${Math.max(1, (Math.abs(r.value) / max) * 100)}%` }} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {spec.cli_command && (
        <div className="pm-cli">
          <code>{spec.cli_command}</code>
          <button type="button" onClick={() => copy(spec.cli_command as string)}>
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      )}
    </section>
  );
}
