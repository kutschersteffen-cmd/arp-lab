import type { ReactNode } from "react";
import type { S } from "../../../types";
import { SERIES_LABEL, ledgerHref, pctText, relationText, valueText } from "./ledgerFormat";

type OnFact = (factId: number, opener: HTMLElement) => void;
type Row = S["ValueRow"];

const NONE = "No data yet.";
const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : "—");

/** `mapped`, `simulated` and `pending_review` read as a small label next to a value. */
const Marks = ({ marks }: { marks: string[] }) => (
  <>{marks.map((m) => <small key={m} className="ledger-mark">{m.replace("_", " ")}</small>)}</>
);

/** A value; with a fact behind it, a button that opens the fact trail. */
function Value({ row, onFact }: { row: Row | null; onFact: OnFact }) {
  if (!row) return <>—</>;
  return (
    <>
      <button type="button" className="link-button mono" onClick={(e) => onFact(row.fact_id, e.currentTarget)}>{valueText(row.value, row.unit)}</button>
      <Marks marks={row.marks} />
    </>
  );
}

function Table({ caption, head, children }: { caption: string; head: string[]; children: ReactNode }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <caption className="visually-hidden">{caption}</caption>
        <thead><tr>{head.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="ledger-section"><h3>{title}</h3>{children}</section>
);

function Profile({ c }: { c: S["ProfileContent"] }) {
  const top = c.concentration.top_segment;
  if (!c.risk_count && !top) return <p className="muted">{NONE}</p>;
  return (
    <>
      {top && <Section title="Concentration"><p>Largest segment: <strong>{top.name}</strong>{top.share_pct != null && <span className="mono"> {pctText(top.share_pct)}</span>}</p></Section>}
      {c.risk_count > 0 && (
        <Section title={`Risk factors (${c.risk_count})`}>
          <ul className="ledger-list">
            {c.risks.map((r) => <li key={r.title}>{r.title} <span className="muted">{r.theme}</span></li>)}
          </ul>
          {c.risk_count > c.risks.length && <p className="muted">Showing {c.risks.length} of {c.risk_count}.</p>}
        </Section>
      )}
    </>
  );
}

function Activities({ c }: { c: S["ActivitiesContent"] }) {
  if (!c.classifications.length && !c.themes.length) return <p className="muted">{NONE}</p>;
  return (
    <>
      {c.classifications.length > 0 && (
        <Section title="Classifications">
          <Table caption="Classifications" head={["Scheme", "Code", "Share", "Basis", "Source"]}>
            {c.classifications.map((x) => (
              <tr key={`${x.scheme}:${x.code}`}>
                <td>{x.scheme}</td>
                <td className="mono">{x.code}<Marks marks={x.marks} /></td>
                <td className="mono">{x.share_pct != null ? pctText(x.share_pct) : "—"}</td>
                <td>{x.basis}</td>
                <td className="muted">{x.source}</td>
              </tr>
            ))}
          </Table>
        </Section>
      )}
      {c.themes.length > 0 && (
        <Section title="Theme runs">
          <ul className="ledger-list">
            {c.themes.map((t) => <li key={t.run_id}><a href={`#/theme/${encodeURIComponent(t.run_id)}`}>{t.run_id}</a> <span className="muted mono">{day(t.created_at)}</span></li>)}
          </ul>
        </Section>
      )}
    </>
  );
}

/** Trends and finances: one row per series, one column per fiscal year. */
function Series({ c, caption, cagr, onFact }: { c: S["SeriesContent"]; caption: string; cagr?: number | null; onFact: OnFact }) {
  if (!c.years.length) return <p className="muted">{NONE}</p>;
  return (
    <>
      {cagr != null && <p className="muted">Revenue CAGR <strong className="mono">{cagr > 0 ? "+" : ""}{pctText(cagr)}</strong></p>}
      <Table caption={caption} head={["", ...c.years.map((y) => `FY${y}`)]}>
      {Object.entries(c.series).map(([key, rows]) => (
        <tr key={key}>
          <th scope="row">{SERIES_LABEL[key] ?? key}</th>
          {rows.map((r, i) => <td key={c.years[i]}><Value row={r} onFact={onFact} /></td>)}
        </tr>
      ))}
      </Table>
    </>
  );
}

function Segments({ c }: { c: S["SegmentsContent"] }) {
  if (!c.axes.length) return <p className="muted">{NONE}</p>;
  return (
    <>
      {c.axes.map((a) => (
        <Section key={a.axis} title={`By ${a.axis}${c.fy != null ? ` · FY${c.fy}` : ""}`}>
          <Table caption={`Revenue by ${a.axis}`} head={["Segment", "Revenue", "Share"]}>
            {a.items.map((i) => (
              <tr key={i.name}>
                <td>{i.name}</td>
                <td className="mono">{valueText(i.value, "USD million")}</td>
                <td className="mono">{i.share_pct != null ? pctText(i.share_pct) : "—"}</td>
              </tr>
            ))}
          </Table>
        </Section>
      ))}
    </>
  );
}

function Relations({ c }: { c: S["RelationsContent"] }) {
  const sides = ([["out", "Outgoing", c.out], ["in", "Incoming", c.in]] as const).filter(([, , rows]) => rows.length > 0);
  if (!sides.length) return <p className="muted">{NONE}</p>;
  return (
    <>
      {sides.map(([dir, title, rows]) => (
        <Section key={dir} title={title}>
          <Table caption={title} head={["Relation", "Company", "Share", "Source", "Evidence"]}>
            {rows.map((r) => (
              <tr key={`${r.kind}:${r.company.id}:${r.effective_date}`}>
                <td>{relationText(r.kind, dir)}</td>
                <td><a href={ledgerHref(r.company.id)}>{r.company.name}</a></td>
                <td className="mono">{r.share_pct != null ? `${r.share_pct}%` : "—"}</td>
                <td className="muted">{r.source}</td>
                <td>{r.quote ? <q>{r.quote}</q> : "—"}{!r.grounded && <small className="ledger-mark">not verified</small>}</td>
              </tr>
            ))}
          </Table>
        </Section>
      ))}
    </>
  );
}

function Transition({ c, onFact }: { c: S["TransitionContent"]; onFact: OnFact }) {
  if (!c.rows.length) return <p className="muted">{NONE}</p>;
  return (
    <Table caption="Transition values" head={["Indicator", "Period", "Value"]}>
      {c.rows.map((r) => (
        <tr key={r.fact_id}>
          <td>{r.label}</td>
          <td className="mono">{r.fy ?? "—"}</td>
          <td><Value row={r} onFact={onFact} /></td>
        </tr>
      ))}
    </Table>
  );
}

function Stewardship({ c }: { c: S["StewardshipContent"] }) {
  if (!c.engagements.length && !c.votes.length) return <p className="muted">{NONE}</p>;
  return (
    <>
      {c.engagements.length > 0 && (
        <Section title="Engagements">
          <Table caption="Engagements" head={["Engagement", "Status", "Theme"]}>
            {c.engagements.map((e) => <tr key={e.engagement_id}><td className="mono">{e.engagement_id}</td><td>{e.status ?? "—"}</td><td>{e.theme ?? "—"}</td></tr>)}
          </Table>
        </Section>
      )}
      {c.votes.length > 0 && (
        <Section title="Votes">
          <Table caption="Vote meetings" head={["Meeting", "Date", "Type", "Items"]}>
            {c.votes.map((v) => <tr key={v.meeting_id}><td className="mono">{v.meeting_id}</td><td className="mono">{day(v.meeting_date)}</td><td>{v.meeting_type ?? "—"}</td><td className="mono">{v.items}</td></tr>)}
          </Table>
        </Section>
      )}
    </>
  );
}

function Holdings({ c }: { c: S["HoldingsContent"] }) {
  if (!c.holders.length) return <p className="muted">{NONE}</p>;
  return (
    <Table caption="Holders" head={["Holder", "Kind", "Weight", "As of"]}>
      {c.holders.map((h) => (
        <tr key={`${h.kind}:${h.holder_id}`}>
          <td className="mono">{h.holder_id}</td><td>{h.kind}</td>
          <td className="mono">{h.weight_pct != null ? `${h.weight_pct.toFixed(2)}%` : "—"}</td>
          <td className="mono">{h.as_of_date}</td>
        </tr>
      ))}
    </Table>
  );
}

function Sources({ c }: { c: S["SourcesContent"] }) {
  if (!c.documents.length && !c.runs.length && !c.provider_loads.length && !c.argus_ledger) return <p className="muted">{NONE}</p>;
  return (
    <>
      {c.argus_ledger && <p><a href={`#/argus/ledger/${encodeURIComponent(c.argus_ledger)}`}>Open the Argus ledger</a></p>}
      {c.provider_loads.length > 0 && (
        <Section title="Provider data">
          <ul className="ledger-list">{c.provider_loads.map((p) => <li key={p.source_label}>{p.source_label} <span className="muted mono">as of {day(p.as_of)}</span></li>)}</ul>
        </Section>
      )}
      {c.documents.length > 0 && (
        <Section title="Documents">
          <Table caption="Documents" head={["Title", "Type", "Published"]}>
            {c.documents.map((d) => <tr key={d.doc_id}><td>{d.title}</td><td>{d.doc_type}</td><td className="mono">{day(d.published_at)}</td></tr>)}
          </Table>
        </Section>
      )}
      {c.runs.length > 0 && (
        <Section title="Runs">
          <Table caption="Runs" head={["Run", "Type", "Status", "Created"]}>
            {c.runs.map((r) => <tr key={r.run_id}><td className="mono">{r.run_id}</td><td>{r.run_type}</td><td>{r.status}</td><td className="mono">{day(r.created_at)}</td></tr>)}
          </Table>
        </Section>
      )}
    </>
  );
}

/** The body of the ledger tab the API returned; `content` is typed by `tab`, which the API's union cannot narrow. */
export function LedgerBody({ data, onFact }: { data: S["LedgerOut"]; onFact: OnFact }) {
  const c = data.content;
  switch (data.tab) {
    case "profile": return <Profile c={c as S["ProfileContent"]} />;
    case "activities": return <Activities c={c as S["ActivitiesContent"]} />;
    case "trends": return <Series c={c as S["SeriesContent"]} caption="Revenue, capex and R&D by fiscal year" cagr={(c as S["TrendsContent"]).cagr_pct} onFact={onFact} />;
    case "finances": return <Series c={c as S["SeriesContent"]} caption="Operating income, free cash flow and net debt by fiscal year" onFact={onFact} />;
    case "segments": return <Segments c={c as S["SegmentsContent"]} />;
    case "relations": return <Relations c={c as S["RelationsContent"]} />;
    case "transition": return <Transition c={c as S["TransitionContent"]} onFact={onFact} />;
    case "stewardship": return <Stewardship c={c as S["StewardshipContent"]} />;
    case "holdings": return <Holdings c={c as S["HoldingsContent"]} />;
    case "sources": return <Sources c={c as S["SourcesContent"]} />;
  }
}
