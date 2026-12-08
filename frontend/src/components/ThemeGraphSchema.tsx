import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { typedApi, unwrap } from "../api/typedClient";
import { errorDetail } from "../lib/themeLayers";

interface Props {
  taxonomyId: string;
  version: number;
}

/** What the approved graph would give an extraction schema (spec theme-graph-view, slice 2). It only reads. */
export function ThemeGraphSchema({ taxonomyId, version }: Props) {
  const [picked, setPicked] = useState<string | null>(null);
  const preview = useQuery({
    queryKey: ["theme-graph", taxonomyId, version, "schema-preview"],
    queryFn: async () =>
      unwrap(await typedApi.GET("/api/theme-graph/{taxonomy_id}/{version}/schema-preview", { params: { path: { taxonomy_id: taxonomyId, version } } })),
    retry: false,
  });
  if (preview.isPending) return <p className="muted" role="status">Loading the preview…</p>;
  if (preview.isError) return <p className="error-text" role="alert">The preview could not be loaded: {errorDetail(preview.error)}</p>;
  const { activities, left_out: leftOut } = preview.data;
  const current = activities.find((a) => a.node_id === picked) ?? activities[0];
  return (
    <div className="tg-body">
      <section className="tg-schema">
        <h2>Fields this graph would give an extraction schema</h2>
        <p>
          Preview only. Nothing is saved. Every approved business activity gets the same fields as today (four percentage fields and twelve
          evidence fields). The graph adds search words: names, synonyms and translations of the products and materials the activity
          produces or uses. The Schema Workbench saves, tests and releases the schema.
        </p>
        {leftOut.length > 0 && (
          <p className="tg-banner" role="status">
            <span className="tg-dot" data-proposed aria-hidden="true" />
            {leftOut.length === 1 ? "1 proposed activity is left out until it is approved: " : `${leftOut.length} proposed activities are left out until they are approved: `}
            {leftOut.map((a) => a.name).join(", ")}.
          </p>
        )}
        {activities.length === 0 && <p className="muted">No approved business activity yet.</p>}
        {activities.length > 0 && (
          <table className="tg-table">
            <thead><tr><th>Business activity</th><th>Fields</th><th>Words from graph</th></tr></thead>
            <tbody>
              {activities.map((a) => (
                <tr key={a.node_id} data-selected={a.node_id === current?.node_id || undefined}>
                  <td><button type="button" onClick={() => setPicked(a.node_id)}>{a.name}</button></td>
                  <td>{a.field_count}</td>
                  <td>+{a.words.length}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="tg-workbench">
          <button type="button" disabled aria-describedby="tg-workbench-note">Create in Schema Workbench</button>
          <span id="tg-workbench-note">Available when the Schema Workbench is released</span>
        </p>
      </section>
      {current && (
        <aside className="tg-panel" aria-label="Activity fields">
          <h2>{current.name}</h2>
          <p className="tg-panel-kind">{current.field_count} fields · {current.words.length} words from the graph</p>
          <ul className="tg-fields" aria-label="Fields">
            {current.fields.map((f) => <li key={f.field_id}><span>{f.name.replace(`${current.name}: `, "")}</span><span>{f.data_type}</span></li>)}
          </ul>
          <p className="tg-panel-kind">Words added:</p>
          <p className="tg-words" aria-label="Words">{current.words.join(", ")}</p>
        </aside>
      )}
    </div>
  );
}
