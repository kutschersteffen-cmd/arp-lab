import "./radar.css";
import { useMemo } from "react";
import { layoutRadar, flagLabel } from "../lib/radar";
import type { RadarTheme } from "../types";

/** The Theme Radar chart (spec theme-radar-screen): x = mentions in the theme's last scan, y = burst, dot size = companies
 * named, a tail through the theme's scans. Used on the Theme Radar page and the R&D Lab Overview. */
export function RadarChart({
  themes,
  selectedId,
  onSelect,
  height = 250,
}: {
  themes: RadarTheme[];
  selectedId?: string | null;
  onSelect: (radarId: string) => void;
  height?: number;
}) {
  const layout = useMemo(() => layoutRadar(themes, height), [themes, height]);
  const { plot, width } = layout;
  return (
    <svg className="radar-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label="Theme Radar chart">
      {layout.xTicks.map((t) => (
        <g key={`x${t.v}`}>
          <line className="radar-grid" x1={t.x} y1={plot.top} x2={t.x} y2={plot.bottom} />
          <text className="radar-tick" x={t.x} y={plot.bottom + 16} textAnchor="middle">{t.v}</text>
        </g>
      ))}
      {layout.yTicks.map((t) => (
        <g key={`y${t.v}`}>
          <line className="radar-grid" x1={plot.left} y1={t.y} x2={plot.right} y2={t.y} />
          <text className="radar-tick" x={plot.left - 8} y={t.y + 4} textAnchor="end">{t.v}</text>
        </g>
      ))}
      {layout.lines.map((l, i) => (
        <g key={l.id}>
          <line className="radar-threshold" x1={plot.left} y1={l.y} x2={plot.right} y2={l.y} />
          {(i === 0 || Math.abs(l.y - layout.lines[0].y) >= 14) && (
            <text className="radar-threshold-text" x={plot.right - 4} y={l.y - 4} textAnchor="end">{l.id} {l.id === "accelerating" ? 8 : 3}</text>
          )}
        </g>
      ))}
      <text className="radar-axis" x={(plot.left + plot.right) / 2} y={plot.bottom + 33} textAnchor="middle">mentions in the last scan</text>
      <text className="radar-axis" transform={`translate(12 ${(plot.top + plot.bottom) / 2}) rotate(-90)`} textAnchor="middle">burst</text>
      {[...layout.dots].reverse().map((d) => (
        <g key={d.id} className="radar-theme" data-tone={d.flag}>
          {d.tail && <polyline className="radar-tail" data-tail={d.id} points={d.tail} />}
          <circle
            className="radar-dot"
            data-radar-id={d.id}
            data-selected={d.id === selectedId || undefined}
            cx={d.x} cy={d.y} r={d.r}
            aria-label={`${d.label}, ${flagLabel(d.flag)}`}
            onClick={() => onSelect(d.id)}
          />
          {d.text && <text className="radar-label" x={d.text.x} y={d.text.y} textAnchor={d.text.anchor}>{d.label}</text>}
        </g>
      ))}
    </svg>
  );
}
