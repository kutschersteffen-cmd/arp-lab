import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { apiMessage } from "../lib/apiError";
import { useMe } from "../lib/reviewer";
import { setPendingRatingName } from "../lib/ratingBoard";
import { RatingBoard } from "./RatingBoard";

function NewRating() {
  const [asking, setAsking] = useState(false);
  const [name, setName] = useState("");
  if (!asking) return <button type="button" onClick={() => setAsking(true)}>New rating</button>;
  return (
    <form className="rb-newrating" onSubmit={(e) => { e.preventDefault(); setPendingRatingName(name.trim()); window.location.hash = "#/argus/ratings/new"; }}>
      <label>Rating name <input type="text" value={name} onChange={(e) => setName(e.target.value)} autoFocus placeholder="Climate credibility" /></label>
      <button type="submit">Create</button>
      <button type="button" className="secondary" onClick={() => setAsking(false)}>Cancel</button>
    </form>
  );
}

/** `#/argus/ratings`: the ratings, newest first. */
export function RatingsList() {
  const me = useMe();
  const ratings = useQuery({ queryKey: ["ratings"], queryFn: api.listRatings });
  return (
    <div className="page rb-page">
      <div className="rb-head">
        <h1>Ratings</h1>
        {me != null && me.role !== "viewer" && <NewRating />}
      </div>
      <p className="rb-dim">One verdict per company from many Argus fields: weights, thresholds and rules you build by dragging.</p>
      {ratings.isError && <p className="error-text" role="alert">{apiMessage(ratings.error)}</p>}
      {ratings.isPending && <p className="muted" role="status">Loading…</p>}
      {ratings.data && ratings.data.length === 0 && <p className="muted">No rating yet.</p>}
      {ratings.data && ratings.data.length > 0 && (
        <div className="table-wrap">
          <table className="data-table" aria-label="Ratings">
            <thead><tr><th scope="col">Name</th><th scope="col">Latest version</th><th scope="col">Status</th></tr></thead>
            <tbody>
              {ratings.data.map((r) => (
                <tr key={r.id}>
                  <th scope="row" className="rb-rowhead"><a href={`#/argus/ratings/${r.id}/v/${r.version}`}>{r.name}</a></th>
                  <td className="mono">v{r.version}</td>
                  <td><span className="rb-pill" data-state={r.status}>{r.status === "ratified" ? "Ratified" : "Draft"}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** What follows `#/argus/ratings`: nothing is the list, `new` an unsaved board, `{id}/v/{n}` a saved version. */
export function RatingsRoute({ params }: { params: string[] }) {
  if (params.length === 0) return <RatingsList />;
  if (params.length === 1 && params[0] === "new") return <RatingBoard ratingId={null} version={null} />;
  if (params.length === 3 && params[1] === "v" && /^\d+$/.test(params[2])) return <RatingBoard key={`${params[0]}/${params[2]}`} ratingId={params[0]} version={Number(params[2])} />;
  return <div className="page"><p className="muted">There is no such rating screen. <a href="#/argus/ratings">Back to Ratings</a></p></div>;
}
