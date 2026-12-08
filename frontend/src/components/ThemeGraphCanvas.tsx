import { useEffect, useRef } from "react";
import {
  CARD,
  KIND_LABEL,
  canvasSize,
  edgePath,
  place,
  type Column,
  type GraphEdge,
  type Placed,
  type TraceNode,
} from "../lib/themeGraphView";

interface Props {
  columns: Column[];
  edges: GraphEdge[];
  focusId: string;
  onPick: (nodeId: string) => void;
}

function Card({ node, focusId, onPick, style }: { node: TraceNode; focusId: string; onPick: (id: string) => void; style?: React.CSSProperties }) {
  const proposed = node.status === "proposed";
  return (
    <button
      type="button"
      className="tg-card"
      data-proposed={proposed || undefined}
      aria-current={node.node_id === focusId ? "true" : undefined}
      style={style}
      onClick={() => onPick(node.node_id)}
    >
      <span className="tg-card-meta">
        <span className="tg-dot" data-proposed={proposed || undefined} aria-hidden="true" />
        <span className="tg-card-kind" title={`${proposed ? "Proposed · " : ""}${KIND_LABEL[node.kind]}`}>{proposed ? "Proposed · " : ""}{KIND_LABEL[node.kind]}</span>
        {node.distance != null && <span className="tg-dist" title="Steps to the theme">d{node.distance}</span>}
      </span>
      <span className="tg-card-title">{node.name}</span>
    </button>
  );
}

function MoreLine({ hidden }: { hidden: number }) {
  return hidden > 0 ? <p className="tg-more">+{hidden} more</p> : null;
}

/** The columns of a trace, drawn on a canvas with the edges between the cards. */
export function TraceColumns({ columns, edges, focusId, onPick }: Props) {
  const canvas = useRef<HTMLDivElement>(null);
  // The canvas can be wider than its stage: keep the focus card in view (no scroll when it already is).
  useEffect(() => {
    canvas.current?.querySelector('[aria-current="true"]')?.scrollIntoView?.({ inline: "nearest", block: "nearest" });
  }, [focusId, columns]);
  const placed = place(columns);
  const at = new Map<string, Placed>(placed.map((p) => [p.node.node_id, p]));
  const { w, h } = canvasSize(columns);
  const drawn = edges.flatMap((e) => {
    const from = at.get(e.from_node_id);
    const to = at.get(e.to_node_id);
    if (!from || !to) return [];
    return [{ edge: e, from, to, touchesFocus: e.from_node_id === focusId || e.to_node_id === focusId }];
  });
  return (
    <div ref={canvas} className="tg-canvas" style={{ width: w, height: h }}>
      {columns.map((c, i) => (
        <span key={c.step} className="tg-col-head" style={{ left: i * (CARD.w + CARD.gap) }}>{c.label}</span>
      ))}
      <svg width={w} height={h} aria-hidden="true">
        {drawn.map(({ edge, from, to, touchesFocus }) => (
          <path key={edge.edge_id} d={edgePath(from, to)} className="tg-edge" data-proposed={edge.status === "proposed" || undefined} data-focus={touchesFocus || undefined} />
        ))}
      </svg>
      {drawn.filter((d) => d.touchesFocus).map(({ edge, from, to }) => (
        <span
          key={edge.edge_id}
          className="tg-edge-label"
          style={{ left: (Math.min(from.x, to.x) + CARD.w + Math.max(from.x, to.x)) / 2, top: (from.y + to.y) / 2 + CARD.h / 2 }}
        >
          {edge.relation}
        </span>
      ))}
      {placed.map((p) => (
        <Card key={p.node.node_id} node={p.node} focusId={focusId} onPick={onPick} style={{ left: p.x, top: p.y, width: CARD.w }} />
      ))}
      {columns.map((c, i) => (
        <div key={c.step} className="tg-more-at" style={{ left: i * (CARD.w + CARD.gap), top: CARD.top + c.nodes.length * CARD.pitch, width: CARD.w }}>
          <MoreLine hidden={c.hidden} />
        </div>
      ))}
    </div>
  );
}

/** The same trace on a phone: one group per column, indented a step further for each. */
export function TraceList({ columns, focusId, onPick }: Omit<Props, "edges">) {
  return (
    <div className="tg-list">
      {columns.map((c, i) => (
        <section key={c.step} aria-label={c.label} style={{ marginLeft: i * 12 }}>
          <h3 className="tg-col-head-static">{c.label}</h3>
          {c.nodes.map((n) => <Card key={n.node_id} node={n} focusId={focusId} onPick={onPick} />)}
          <MoreLine hidden={c.hidden} />
        </section>
      ))}
    </div>
  );
}
