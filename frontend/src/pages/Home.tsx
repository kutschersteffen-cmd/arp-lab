import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { DecisionPanel } from "../components/DecisionPanel";
import { WorkspaceDrawing } from "../components/WorkspaceDrawing";
import { WorkspaceIcon } from "../components/WorkspaceIcon";
import { activatable } from "../lib/activatable";
import { ORDERED_WORKSPACES, homeRows, itemChip, itemValue, openCounts, pillWorkspaces, workspaceOfItem } from "../lib/home";
import { useRuns } from "../lib/hubData";
import { itemTitle } from "../lib/itemTitle";
import type { WorkspaceId } from "../lib/processes";
import { queryKeys } from "../lib/queryClient";
import { useMe } from "../lib/reviewer";
import { useNarrow } from "../lib/useNarrow";
import { cardView, heroCaption, needsYouText, workingSentence } from "../lib/workspaceCard";
import type { ReviewItem } from "../types";
import { useHouseFlow } from "./ProcessHub";
import "../styles/home.css";

const DECIDED_NOTE_MS = 8000;
// An item key is only unique within its run.
const keyOf = (i: ReviewItem) => `${i.run_id}/${i.item_key}`;

/** `#/home`: a greeting, the five workspaces, and the review items that wait longest, decided in place. */
export function HomePage() {
  const { runs, error, retry } = useRuns();
  const { flow, error: flowError } = useHouseFlow();
  // The query App keeps for the sidebar count, so a decision here (announce() fires "arp:decided") refreshes both.
  const waitingQuery = useQuery({ queryKey: queryKeys.waiting, queryFn: () => api.getWaiting() });
  const waiting = waitingQuery.isError ? null : (waitingQuery.data?.total ?? null);
  const reviewer = useMe()?.name.trim() ?? "";
  const items = useQuery({ queryKey: queryKeys.reviewItems, queryFn: () => api.listReviewItems().then((r) => r.items) }).data ?? [];
  const queryClient = useQueryClient();
  const phone = useNarrow("(max-width: 640px)");

  const [opened] = useState(() => new Date());
  const hour = opened.getHours();
  const greeting = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
  // The loopback dev sign-in is called "dev"; a greeting without a name reads better than "Good morning, dev."
  const name = reviewer === "dev" ? "" : reviewer;
  // Unknown counts are left out, never shown as zero.
  const working = runs && !error ? runs.filter((r) => r.status === "running").length : 0;
  const lead = runs && !error ? workingSentence(runs) : null;
  const needs = needsYouText(waiting);

  // A drawing's first known status is drawn in place; StewardIQ also reads the house flow, so it waits for it too.
  const flowSettled = flow !== null || flowError !== null;
  const counts = openCounts(items);

  const [filter, setFilter] = useState<WorkspaceId | null>(null);
  const [chosen, setChosen] = useState<ReviewItem | null>(null);
  const { rows, total, dateOf } = homeRows(items, runs ?? [], filter);

  const panel = chosen && (
    <DecisionPanel
      item={chosen}
      onClose={() => setChosen(null)}
      // The decided item leaves the list; its panel stays while the note shows, then closes.
      onDecided={() => {
        void queryClient.invalidateQueries({ queryKey: queryKeys.reviewItems });
        const decided = keyOf(chosen);
        window.setTimeout(() => setChosen((c) => (c && keyOf(c) === decided ? null : c)), DECIDED_NOTE_MS);
      }}
    />
  );

  return (
    <div className="home">
      <header className="home-head">
        <p className="home-crumb">
          Home <span>{heroCaption(opened)}</span>
        </p>
        {working > 0 && (
          <p className="home-pill">
            <i aria-hidden="true" />
            {working} {working === 1 ? "agent" : "agents"} working
          </p>
        )}
        <h1>
          {greeting}
          {name ? `, ${name}` : ""}.
        </h1>
        <div className="home-lead-row">
          <p className="home-lead">
            {lead}
            {needs && lead ? " " : ""}
            {needs && <a href="#/review">{needs}</a>}
          </p>
          <div className="home-actions">
            <a className="home-button" href="#/reporting">Reports</a>
            <a className="home-button home-button-primary" href="#/review">Open Needs you</a>
          </div>
        </div>
      </header>
      {error && (
        <p className="error-text" role="alert">
          Runs could not be loaded: {error}. {runs ? "Showing the last answer." : "Counts are unknown until the backend responds."}{" "}
          <button className="link-button" onClick={retry}>
            Retry
          </button>
        </p>
      )}

      <div className="home-body">
        <section className="home-band" aria-labelledby="home-ws-title">
          <div className="home-title">
            <h2 id="home-ws-title">Workspaces</h2>
            <p>Each runs its own processes. Amber means a person must act.</p>
          </div>
          <div className="home-cards">
            {ORDERED_WORKSPACES.map((w) => {
              const tone = runs ? cardView(w, runs, flow, opened).status.tone : null;
              const known = runs !== null && (flowSettled || !w.processes.some((p) => p.steps.some((s) => s.stage)));
              const n = w.processes.length;
              return (
                <a key={w.id} className="home-card" href={`#/${w.id}`}>
                  <span className="home-card-fig">
                    <WorkspaceDrawing id={w.id} accent={tone === "wait" || tone === "now" ? tone : null} known={known} fit />
                  </span>
                  <span className="home-card-name">{w.name}</span>
                  <span className="home-card-meta">
                    {n} {n === 1 ? "process" : "processes"}
                    {counts[w.id] > 0 ? ` · ${counts[w.id]} need you` : ""}
                  </span>
                  <span className="home-card-purpose">{w.purpose}</span>
                </a>
              );
            })}
          </div>
        </section>

        <section className="home-needs" aria-labelledby="home-needs-title">
          <div className="home-title">
            <h2 id="home-needs-title">Needs you first</h2>
            <p>Oldest first, across all workspaces.</p>
          </div>
          <div className="home-pills">
            <button type="button" className="home-chip" aria-pressed={filter === null} onClick={() => setFilter(null)}>
              All <span>{items.length}</span>
            </button>
            {pillWorkspaces(items).map((w) => (
              <button key={w.id} type="button" className="home-chip" aria-pressed={filter === w.id} onClick={() => setFilter(w.id)}>
                {w.short ?? w.name} <span>{counts[w.id]}</span>
              </button>
            ))}
          </div>
          <div className={chosen && !phone ? "home-split home-split-open" : "home-split"}>
            <div>
              <div className="home-rows">
                {rows.map((item) => (
                  <div key={keyOf(item)} className="home-row" role="button" data-chosen={(chosen && keyOf(chosen) === keyOf(item)) || undefined} {...activatable(() => setChosen(item))}>
                    <WorkspaceIcon id={workspaceOfItem(item)?.id ?? "argus"} hot />
                    <span className="home-row-title">{itemTitle(item)}</span>
                    <span className="home-row-chip">{itemChip(item)}</span>
                    <span className="home-row-value">{itemValue(item)}</span>
                    <span className="home-row-date">{dateOf(item)}</span>
                  </div>
                ))}
              </div>
              {total > 0 && <p className="home-showing">Showing {rows.length} of {total}</p>}
            </div>
            {panel && !phone && <div className="home-panel">{panel}</div>}
          </div>
        </section>
      </div>
      {panel && phone && (
        <>
          <div className="home-scrim" onClick={() => setChosen(null)} aria-hidden="true" />
          <div className="home-sheet" role="dialog" aria-modal="true" aria-label="Decide a review item">
            {panel}
          </div>
        </>
      )}
    </div>
  );
}
