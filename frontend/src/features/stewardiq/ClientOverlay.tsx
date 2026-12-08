import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { typedApi, unwrap } from "../../api/typedClient";
import type { S } from "../../types";
import { useMe } from "../../lib/reviewer";

type Mandate = S["Mandate"];
type Overlay = S["Overlay"];
type ClientException = S["ClientException"];
type ExceptionType = S["ClientExceptionCreate"]["exception_type"];

const HOUSE = "house";
const TYPES: ExceptionType[] = ["exclusion_list", "programme_override", "threshold_override", "reporting_overlay"];
const eur = new Intl.NumberFormat("en-GB", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
const words = (s: string) => s.replace(/_/g, " ");
/** "403: <detail>" from `unwrap` -> the server's detail text. */
const detail = (e: unknown) => String((e as Error)?.message ?? e).replace(/^\d{3}: /, "");

const mandates = () => typedApi.GET("/api/stewardship/mandates").then((r) => unwrap(r).mandates);
const overlay = (id: string) =>
  typedApi.GET("/api/stewardship/mandates/{mandate_id}/overlay", { params: { path: { mandate_id: id } } }).then(unwrap);

function go(id: string) {
  window.location.hash = id === HOUSE ? "#/stewardship/mandates" : `#/stewardship/mandates/${encodeURIComponent(id)}`;
}

function Figures({ o }: { o: Overlay }) {
  const tiles: [string, string][] = [
    ["AUM (EUR)", eur.format(o.aum_eur)],
    ["Companies held", String(o.company_count)],
    ["Engaged by the house", String(o.engaged_count)],
    ["Follows house view", `${o.house_view_pct.toFixed(1)}%`],
  ];
  return (
    <div className="stat-tile-grid">
      {tiles.map(([label, value]) => (
        <div key={label} className="stat-tile">
          <span className="stat-value">{value}</span>
          <span className="stat-label">{label}</span>
        </div>
      ))}
    </div>
  );
}

function Holdings({ o }: { o: Overlay }) {
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead>
          <tr>
            <th>Company</th>
            <th>Exposure (EUR)</th>
            <th>Weight</th>
            <th>House engagement</th>
            <th>Client exceptions</th>
          </tr>
        </thead>
        <tbody>
          {o.holdings.map((h) => (
            <tr key={h.company_id}>
              <td>
                <a href={`#/companies/${encodeURIComponent(h.company_id)}`}>{h.name}</a>
              </td>
              <td>{eur.format(h.exposure_eur)}</td>
              <td>{`${h.weight_pct.toFixed(2)}%`}</td>
              <td>{h.engaged ? `${h.open_issues} open issue${h.open_issues === 1 ? "" : "s"}` : "Not engaged"}</td>
              <td>{h.live_exceptions}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ExceptionRow({ e, name, mandateId, canDecide }: { e: ClientException; name: string; mandateId: string; canDecide: boolean }) {
  const qc = useQueryClient();
  const decide = useMutation({
    mutationFn: (decision: "adopt" | "decline") =>
      typedApi
        .POST("/api/stewardship/mandates/{mandate_id}/exceptions/{exception_id}/decision", {
          params: { path: { mandate_id: mandateId, exception_id: e.exception_id } },
          body: { decision },
        })
        .then(unwrap),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["stewardiq", "mandates"] }),
  });
  return (
    <tr>
      <td data-label="Company">{name}</td>
      <td data-label="Type">{words(e.exception_type)}</td>
      <td data-label="Note">{e.note}</td>
      <td data-label="Status">{e.status}</td>
      <td data-label="Who">
        {e.created_by && <div>{`recorded by ${e.created_by}`}</div>}
        {e.decided_by && <div>{`decided by ${e.decided_by}`}</div>}
      </td>
      <td>
        {canDecide && e.decision === "pending" && (
          <>
            <button disabled={decide.isPending} onClick={() => decide.mutate("adopt")}>Adopt</button>{" "}
            <button disabled={decide.isPending} onClick={() => decide.mutate("decline")}>Decline</button>
          </>
        )}
        {decide.error && <p className="error-text" role="alert">{detail(decide.error)}</p>}
      </td>
    </tr>
  );
}

function RecordException({ o }: { o: Overlay }) {
  const qc = useQueryClient();
  const [company, setCompany] = useState(o.holdings[0]?.company_id ?? "");
  const [type, setType] = useState<ExceptionType>("exclusion_list");
  const [note, setNote] = useState("");
  const save = useMutation({
    mutationFn: () =>
      typedApi
        .POST("/api/stewardship/mandates/{mandate_id}/exceptions", {
          params: { path: { mandate_id: o.mandate_id } },
          body: { company_id: company, exception_type: type, note },
        })
        .then(unwrap),
    onSuccess: () => {
      setNote("");
      return qc.invalidateQueries({ queryKey: ["stewardiq", "mandates"] });
    },
  });
  return (
    <form
      className="card"
      aria-labelledby="record-exception"
      onSubmit={(ev) => {
        ev.preventDefault();
        save.mutate();
      }}
    >
      <h3 id="record-exception">Record exception</h3>
      <label>
        Company{" "}
        <select value={company} onChange={(ev) => setCompany(ev.target.value)}>
          {o.holdings.map((h) => (
            <option key={h.company_id} value={h.company_id}>{h.name}</option>
          ))}
        </select>
      </label>{" "}
      <label>
        Type{" "}
        <select value={type} onChange={(ev) => setType(ev.target.value as ExceptionType)}>
          {TYPES.map((t) => (
            <option key={t} value={t}>{words(t)}</option>
          ))}
        </select>
      </label>
      <label>
        Note
        <textarea value={note} onChange={(ev) => setNote(ev.target.value)} rows={2} />
      </label>
      <button type="submit" disabled={save.isPending || !company}>Save</button>
      {save.error && <p className="error-text" role="alert">{detail(save.error)}</p>}
    </form>
  );
}

function Exceptions({ o, role }: { o: Overlay; role: string | undefined }) {
  const names = new Map(o.holdings.map((h) => [h.company_id, h.name]));
  return (
    <section aria-labelledby="client-exceptions">
      <h2 id="client-exceptions">Exceptions</h2>
      {o.exceptions.length === 0 ? (
        <p className="muted">No exceptions: this mandate follows the house view everywhere.</p>
      ) : (
        <div className="table-wrap">
          <table className="data-table stack-on-phone">
            <thead>
              <tr>
                <th>Company</th>
                <th>Type</th>
                <th>Note</th>
                <th>Status</th>
                <th>Who</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {o.exceptions.map((e) => (
                <ExceptionRow key={e.exception_id} e={e} name={names.get(e.company_id ?? "") ?? e.company_id ?? ""}
                  mandateId={o.mandate_id} canDecide={role === "approver"} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(role === "analyst" || role === "approver") && <RecordException key={o.mandate_id} o={o} />}
    </section>
  );
}

/** Client overlay: the house view seen through one client mandate (spec stewardiq-client-overlay-design). */
export function ClientOverlay({ mandateId }: { mandateId?: string }) {
  const id = mandateId || HOUSE;
  const role = useMe()?.role;
  const list = useQuery({ queryKey: ["stewardiq", "mandates"], queryFn: mandates });
  const view = useQuery({ queryKey: ["stewardiq", "mandates", id], queryFn: () => overlay(id) });
  const all: Mandate[] = list.data ?? [];
  const clients = all.filter((m) => m.kind === "client");

  return (
    <section className="client-overlay" aria-labelledby="client-overlay">
      <h2 id="client-overlay">Client overlay</h2>
      <p className="help-text">The house engagement record, seen through one client mandate. Exceptions are where a client departs from the house view.</p>
      <label>
        Mandate{" "}
        <select value={id} onChange={(ev) => go(ev.target.value)} disabled={!list.data}>
          {all.map((m) => (
            <option key={m.mandate_id} value={m.mandate_id}>{`${m.label} · ${eur.format(m.aum_eur)}`}</option>
          ))}
        </select>
      </label>
      {list.error && <p className="error-text" role="alert">{detail(list.error)}</p>}
      {view.error && <p className="error-text" role="alert">{detail(view.error)}</p>}
      {view.isPending && <p className="muted" role="status">Loading…</p>}
      {view.data && (
        <>
          <Figures o={view.data} />
          <Holdings o={view.data} />
          {id !== HOUSE && <Exceptions o={view.data} role={role} />}
          {id === HOUSE && list.data && (
            <p className="muted">
              {clients.length === 0
                ? "No client mandates yet. Tag a portfolio with client:<id> to add one."
                : "Pick a client mandate to see where it departs from the house view."}
            </p>
          )}
        </>
      )}
    </section>
  );
}
