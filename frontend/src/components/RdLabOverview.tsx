import "../styles/rdLabOverview.css";
import { useEffect, useRef, useState } from "react";
import { flagLabel, layoutMomentumMap, one, topThemes, type MapDot } from "../lib/radar";
import { errorDetail } from "../lib/themeLayers";
import { useRadar } from "../lib/useRadar";
import type { RadarTheme } from "../types";

const openTheme = (id: string) => { window.location.hash = `#/emergingThemes/${encodeURIComponent(id)}`; };

/** The R&D Lab Overview's radar card: the momentum map of all themes with the ten strongest numbered, and that top-10 list beside it.
 * `link` is the card's own "Open Theme Radar"; the workspace page leaves it out, its head has that button. */
export function RdLabOverview({ link = true }: { link?: boolean }) {
  const radar = useRadar();
  const themes = radar.data?.themes ?? [];
  const [hover, setHover] = useState<string | null>(null);

  return (
    <div className="rdlab-overview">
      {radar.isError ? (
        <p className="error-text" role="alert">The radar could not be loaded: {errorDetail(radar.error)}</p>
      ) : (
        <section className="rdlab-card">
          <div className="rdlab-card-head">
            <h2>What is gaining momentum</h2>
            {link && <a href="#/emergingThemes">Open Theme Radar</a>}
          </div>
          {radar.isPending ? (
            <p className="muted" role="status">Loading the radar…</p>
          ) : themes.length === 0 ? (
            <p className="muted">No scans yet.</p>
          ) : (
            <Momentum themes={themes} period={radar.data?.periods.at(-1) ?? null} hover={hover} setHover={setHover} />
          )}
        </section>
      )}
    </div>
  );
}

function Momentum({ themes, period, hover, setHover }: { themes: RadarTheme[]; period: string | null; hover: string | null; setHover: (id: string | null) => void }) {
  const map = layoutMomentumMap(themes);
  const top = topThemes(themes);
  const { plot } = map;
  // On a phone the map is wider than its box; start at the right, where the strongest themes sit.
  const chart = useRef<HTMLDivElement>(null);
  useEffect(() => { if (chart.current) chart.current.scrollLeft = chart.current.scrollWidth; }, []);
  const hoverProps = (id: string) => ({ "data-on": hover === id || undefined, onMouseEnter: () => setHover(id), onMouseLeave: () => setHover(null) });
  const dotTitle = (d: MapDot) => `${d.label}: ${d.mentions} mentions, burst ${one(d.burst)}, ${flagLabel(d.flag)}`;

  return (
    <>
      <p className="rdlab-caption">
        {themes.length} themes in the latest scan{period ? ` (${period})` : ""}. The {top.length} strongest are numbered.
      </p>
      <div className="rdlab-momentum" data-hl={hover ? "" : undefined}>
        <div className="rdlab-chart" ref={chart}>
          <svg className="rdlab-map" viewBox={`0 0 ${map.width} ${map.height}`} role="img" aria-label="Theme Radar chart">
            {map.zones.map((z) => (
              <g key={z.id}>
                <rect className="rdlab-zone" data-zone={z.id} x={z.x} y={z.y} width={z.w} height={z.h} />
                <text className="rdlab-zone-label" x={z.anchor === "start" ? z.x + 10 : z.x + z.w - 10} y={z.id === "sharp" || z.id === "hot" ? z.y + 18 : z.y + z.h - 10} textAnchor={z.anchor}>{z.label}</text>
              </g>
            ))}
            {map.yTicks.map((t) => (
              <g key={`y${t.v}`}>
                <line className="rdlab-grid" x1={plot.left} x2={plot.right} y1={t.y} y2={t.y} />
                <text className="rdlab-tick" x={plot.left - 8} y={t.y + 4} textAnchor="end">{t.v}</text>
              </g>
            ))}
            {map.xTicks.map((t) => <text key={`x${t.v}`} className="rdlab-tick" x={t.x} y={plot.bottom + 18} textAnchor="middle">{t.v}</text>)}
            <text className="rdlab-tick" x={(plot.left + plot.right) / 2} y={map.height - 4} textAnchor="middle">mentions in the latest scan</text>
            <text className="rdlab-tick" transform={`translate(10 ${(plot.top + plot.bottom) / 2}) rotate(-90)`} textAnchor="middle">burst</text>
            {map.dots.map((d) => (
              <g key={d.id} {...hoverProps(d.id)}>
                <circle className="rdlab-dot" data-radar-id={d.id} data-tone={d.rank ? d.flag : "rest"} cx={d.x} cy={d.y} r={d.rank ? 9.5 : 3.5} onClick={() => openTheme(d.id)}>
                  <title>{dotTitle(d)}</title>
                </circle>
                {d.rank && <text className="rdlab-num" x={d.x} y={d.y}>{d.rank}</text>}
              </g>
            ))}
          </svg>
        </div>
        <div>
          <div className="rdlab-list-head"><span>Top {top.length} themes</span><span>mentions · burst</span></div>
          <ol className="rdlab-list" aria-label={`Top ${top.length} themes`}>
            {top.map((t, i) => (
              <li key={t.radar_id} {...hoverProps(t.radar_id)}>
                <a href={`#/emergingThemes/${encodeURIComponent(t.radar_id)}`} title={t.label}>
                  <span className="rdlab-rank" data-tone={t.flag}>{i + 1}</span>
                  <span className="rdlab-name">{t.label}</span>
                  <span className="rdlab-vals"><b>{t.history.at(-1)?.mention_count ?? 0}</b> · <b>{one(t.burst)}</b></span>
                </a>
              </li>
            ))}
          </ol>
          {themes.length > top.length && <p className="rdlab-more">+ {themes.length - top.length} more themes, the grey dots</p>}
        </div>
      </div>
      <p className="rdlab-caption">
        Zones split at burst {map.split.burst} (the accelerating threshold) and at the median of {map.split.mentions} mentions. Numbered dots that would cover each other are moved a few pixels apart.
      </p>
    </>
  );
}
