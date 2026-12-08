import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import type { components } from "../../api/schema.gen";
import { StepTabs } from "../../components/StepTabs";

type WarRoom = components["schemas"]["WarRoom"];
type Tab = "engagements" | "watchdog" | "voice" | "barriers" | "votes";

const TABS: { id: Tab; label: string }[] = [
  { id: "engagements", label: "Engagements" },
  { id: "watchdog", label: "Watchdog" },
  { id: "voice", label: "VOICE" },
  { id: "barriers", label: "Barriers" },
  { id: "votes", label: "Votes" },
];
const STATUS_WORD: Record<string, string> = { enrolled: "Enrolled", proposed: "Proposed", exited: "Exited", none: "None" };
const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : "—");
const href = (cuuid: string) => `#/issuerWarRoom/${encodeURIComponent(cuuid)}`;

/** Issuer War-Room (spec `stewardiq-issuer-war-room-design`): `#/issuerWarRoom` lists the issuers,
 * `#/issuerWarRoom/<company_uuid>` shows one. Read-only. */
export function IssuerWarRoom({ params }: { params: string[] }) {
  return params[0] ? <OneIssuer key={params[0]} cuuid={params[0]} /> : <IssuerList />;
}

function IssuerList() {
  const [q, setQ] = useState("");
  const list = useQuery({
    queryKey: ["stewardiq", "issuers", q],
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers", { params: { query: { q: q || undefined } } })),
  });
  const rows = list.data?.issuers ?? [];
  return (
    <div className="page">
      <h1>Issuer War-Room</h1>
      <p className="muted">Everything StewardIQ holds on one issuer: programmes, engagements, commitments, VOICE, barriers and votes.</p>
      <input type="search" aria-label="Search issuers" placeholder="Search issuers" value={q} onChange={(e) => setQ(e.target.value)} />
      {list.isError && <p className="error-text" role="alert">{(list.error as Error).message}</p>}
      {list.isPending && <p className="muted" role="status">Loading…</p>}
      {list.data && rows.length === 0 && <p className="muted">No issuers with engagements yet.</p>}
      {rows.length > 0 && (
        <div className="table-wrap"><table className="data-table">
          <thead><tr><th>Issuer</th><th>Sector</th><th>Country</th><th>Engagements</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.company_uuid}>
                <td><a href={href(r.company_uuid)}>{r.name}</a></td>
                <td>{r.sector ?? "—"}</td><td>{r.country ?? "—"}</td><td>{r.engagement_count}</td>
              </tr>
            ))}
          </tbody>
        </table></div>
      )}
    </div>
  );
}

async function downloadBrief(cuuid: string) {
  const { data, error, response } = await typedApi.GET("/api/stewardship/issuers/{company_uuid}/brief", {
    params: { path: { company_uuid: cuuid } }, parseAs: "text",
  });
  if (!response.ok || error !== undefined) throw new Error(`${response.status}: brief failed`);
  const url = URL.createObjectURL(new Blob([data ?? ""], { type: "text/markdown" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `brief_${cuuid}.md`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function OneIssuer({ cuuid }: { cuuid: string }) {
  const [tab, setTab] = useState<Tab>("engagements");
  const [briefError, setBriefError] = useState<string | null>(null);
  const path = { params: { path: { company_uuid: cuuid } } };
  const room = useQuery({
    queryKey: ["stewardiq", "warroom", cuuid], retry: false,
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/warroom", path)),
  });
  const history = useQuery({
    queryKey: ["stewardiq", "warroom-history", cuuid], retry: false, enabled: room.isSuccess,
    queryFn: async () => unwrap(await typedApi.GET("/api/stewardship/issuers/{company_uuid}/history", path)),
  });
  if (room.isPending) return <div className="page"><p className="muted" role="status">Loading…</p></div>;
  if (room.isError) {
    const msg = (room.error as Error).message.replace(/^\d+: /, "");
    return <div className="page"><p className="error-text" role="alert">{msg}</p><a href="#/issuerWarRoom">All issuers</a></div>;
  }
  const w = room.data;
  const items = history.data?.items ?? [];
  return (
    <div className="page">
      <p className="muted"><a href="#/issuerWarRoom">Issuer War-Room</a></p>
      <h1>{w.issuer_name}</h1>
      <p className="muted">{w.sector ?? "Unclassified"} · {w.country ?? "n/a"}</p>
      <div className="chip-row" aria-label="Programmes">
        {w.programmes.map((p) => (
          <span key={p.programme_id} className="chip">
            {p.label}: {p.status === "enrolled" ? <strong>{STATUS_WORD.enrolled}</strong> : STATUS_WORD[p.status] ?? p.status}
          </span>
        ))}
      </div>
      <p><button type="button" onClick={() => { setBriefError(null); downloadBrief(cuuid).catch((e: Error) => setBriefError(e.message)); }}>
        PM brief
      </button></p>
      {briefError && <p className="error-text" role="alert">{briefError}</p>}
      <StepTabs label="War-Room" tabs={TABS} active={tab} onSelect={(id) => setTab(id as Tab)} />
      <section className="card" role="tabpanel">
        {tab === "engagements" && <Engagements w={w} />}
        {tab === "watchdog" && <WatchdogTab w={w} />}
        {tab === "voice" && <Voice w={w} />}
        {tab === "barriers" && <Barriers w={w} />}
        {tab === "votes" && <Votes w={w} />}
      </section>
      <section className="panel-section">
        <h2>Timeline</h2>
        {history.isSuccess && items.length === 0 && <p className="muted">No history yet.</p>}
        <ul>
          {items.map((i) => <li key={`${i.kind}-${i.id}`}>{day(i.occurred_at)} · {i.summary}</li>)}
        </ul>
      </section>
    </div>
  );
}

function Table({ head, rows, empty }: { head: string[]; rows: (string | number)[][]; empty: string }) {
  if (rows.length === 0) return <p className="muted">{empty}</p>;
  return (
    <div className="table-wrap"><table className="data-table">
      <thead><tr>{head.map((h) => <th key={h}>{h}</th>)}</tr></thead>
      <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
    </table></div>
  );
}

function Engagements({ w }: { w: WarRoom }) {
  return (
    <Table head={["Theme", "Status", "Interaction", "Coalition role", "VOICE cap"]} empty="No engagements."
      rows={w.engagements.map((e) => [e.theme ?? "—", e.status ?? "—", e.interaction_class, e.coalition_role, `VOICE cap L${e.max_allowed_influence}`])} />
  );
}

function WatchdogTab({ w }: { w: WarRoom }) {
  const n = w.watchdog.counts;
  return (
    <>
      <p>Open {n.open} · Fulfilled {n.fulfilled} · Broken {n.broken} · Total {n.total}</p>
      <Table head={["Commitment", "Status", "Target date"]} empty="No commitments."
        rows={w.watchdog.commitments.map((c) => [c.text, c.status, c.target_date ?? "—"])} />
    </>
  );
}

function Voice({ w }: { w: WarRoom }) {
  return (
    <Table head={["Level", "Validation", "Date", "Assessed by"]} empty="No VOICE assessments."
      rows={w.voice_assessments.map((v) => [`L${v.influence_level}`, v.validation_status, v.assessment_date, v.assessed_by])} />
  );
}

function Barriers({ w }: { w: WarRoom }) {
  return (
    <Table head={["Region", "Category", "Criterion", "Rating"]} empty="No barrier data for this sector."
      rows={w.sector_barriers.barriers.map((b) => [b.region, b.category, b.criterion, b.rating])} />
  );
}

function Votes({ w }: { w: WarRoom }) {
  return (
    <Table head={["Meeting", "Item", "Vote", ""]} empty="No votes recorded."
      rows={w.votes.map((v) => [day(v.meeting_date), `Item ${v.item_number}: ${v.description}`, v.vote, v.against_management ? "Against management" : ""])} />
  );
}
