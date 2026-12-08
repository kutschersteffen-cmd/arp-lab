// Present threads on the Agent screen (spec presentation-agent, slice 5): a house-deck report made from a brief. The
// turns and the build controls go in the stream, the storyline, deck, findings and sources in the stage. Agent.tsx
// mounts these; the rules live in lib/present.ts.
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { api, downloadFile } from "../api/client";
import { announce } from "../lib/announce";
import { chipLabel, presentChip, refineChanged, refineErrorText, refineHistory, refineResultLines } from "../lib/agent";
import { reviewSlide } from "../lib/findings";
import { listAllRuns, usePoll } from "../lib/poll";
import {
  attachKind, datasetLine, defaultPresentTab, findingGroups, findingSlide, fixPrompt, imageName, PRESENT_TABS, presentTurnKind, tokensLine,
  type PresentTab,
} from "../lib/present";
import type {
  Finding, PresentationIn, PresentationRow, PresentationSources, QuantitativeDataset, RefineTurn, ReportManifest, RunManifest, Storyline,
  TemplateStyleProfile,
} from "../types";
import { DeckView } from "./RefineThread";
import { StepTabs } from "./StepTabs";

const RUNNING_MS = 1000; // while a turn runs or the report is gathering or building
const IDLE_MS = 3000;
const BUSY_STATUS = new Set(["pending", "planning", "rendering"]);

/** Every Present report, re-read every 3 s, for the threads column. */
export function usePresentations(): { rows: PresentationRow[]; error: string | null; reload: () => Promise<void> } {
  const [rows, setRows] = useState<PresentationRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => api.listPresentations().then(
    (r) => { setRows(r); setError(null); },
    (e: Error) => setError(`Present threads could not be loaded: ${e.message}.`),
  ), []);
  usePoll(reload, IDLE_MS);
  return { rows, error, reload };
}

type Turn = RefineTurn & { kind: "storyline" | "deck" };

export type Present = ReturnType<typeof usePresent>;

/** One Present thread's state, shared by its stream, composer and stage. `reportId` null keeps it idle. */
export function usePresent(reportId: string | null, onBuilt?: () => void) {
  const [manifest, setManifest] = useState<ReportManifest | null>(null);
  const [storyline, setStoryline] = useState<Storyline | null>(null);
  const [html, setHtml] = useState<string | null>(null);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [sources, setSources] = useState<PresentationSources | null>(null);
  const [turns, setTurns] = useState<{ storyline: RefineTurn[]; deck: RefineTurn[] } | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null); // under the composer
  const [actionError, setActionError] = useState<string | null>(null); // under Approve & Build, Undo, Re-render
  const [posting, setPosting] = useState(false);
  const [working, setWorking] = useState<"approve" | "render" | "undo" | null>(null);
  const [tab, setTab] = useState<PresentTab>("storyline");
  const [show, setShow] = useState<{ slide: number } | undefined>(undefined);
  const [picked, setPicked] = useState<Finding | null>(null); // the finding last clicked, for **Ask agent to fix**
  const shown = useRef(reportId);
  shown.current = reportId;
  const seen = useRef(""); // what the documents were last read for: refetch them only when this changes
  const tabSet = useRef(false); // the default tab is picked once the manifest first loads

  const reload = useCallback(async () => {
    if (!reportId) return;
    const asked = reportId;
    try {
      const [m, s, d] = await Promise.all([
        api.getReport(reportId), api.listRefineTurns("storyline", reportId), api.listRefineTurns("deck", reportId),
      ]);
      if (shown.current !== asked) return;
      setManifest(m);
      setTurns({ storyline: s, deck: d });
      if (!tabSet.current) {
        tabSet.current = true;
        setTab(defaultPresentTab(m));
      }
      const key = [m.status, m.updated_at, m.deck_edited_since_render, ...[...s, ...d].map((t) => `${t.turn_id}:${t.status}`)].join("|");
      if (key !== seen.current) {
        const [sl, h, f, src] = await Promise.all([
          m.status === "storyline_ready" || m.has_deck ? api.getStoryline(reportId).catch(() => null) : null,
          m.has_deck ? api.getDeckHtml(reportId) : null,
          m.has_deck ? api.getReportFindings(reportId).then((r) => r.findings).catch(() => []) : [],
          BUSY_STATUS.has(m.status) && m.status !== "rendering" ? null : api.getPresentationSources(reportId).catch(() => null),
        ]);
        if (shown.current !== asked) return;
        seen.current = key;
        setStoryline(sl);
        setHtml(h);
        setFindings(f);
        setSources(src);
      }
      setLoadError(null);
    } catch (e) {
      if (shown.current === asked) setLoadError((e as Error).message);
    }
  }, [reportId]);

  // A new thread starts empty and loads at once.
  useEffect(() => {
    setManifest(null);
    setStoryline(null);
    setHtml(null);
    setFindings([]);
    setSources(null);
    setTurns(null);
    setLoadError(null);
    setError(null);
    setActionError(null);
    setPosting(false);
    setWorking(null);
    setTab("storyline");
    setShow(undefined);
    setPicked(null);
    seen.current = "";
    tabSet.current = false;
    void reload();
  }, [reload]);

  const all: Turn[] = turns
    ? [...turns.storyline.map((t) => ({ ...t, kind: "storyline" as const })), ...turns.deck.map((t) => ({ ...t, kind: "deck" as const }))]
      .sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at))
    : [];
  const running = all.some((t) => t.status === "running");
  const kind = manifest ? presentTurnKind(manifest) : null;
  usePoll(reload, running || (manifest !== null && BUSY_STATUS.has(manifest.status)) ? RUNNING_MS : IDLE_MS, reportId !== null);

  // The deck tab opens once a build lands.
  const hadDeck = useRef(false);
  useEffect(() => {
    const has = !!manifest?.has_deck;
    if (has && !hadDeck.current && tabSet.current) setTab("deck");
    hadDeck.current = has;
  }, [manifest?.has_deck]);

  /** Posts an instruction to the storyline or the deck; true once the API took it (202). */
  async function send(message: string): Promise<boolean> {
    if (!reportId || !turns || !kind) return false;
    const asked = reportId;
    setPosting(true);
    setError(null);
    const r = await api.refineWrite(`/api/refine/${kind}/${encodeURIComponent(reportId)}/turns`, { message, history: refineHistory(turns[kind]) });
    if (r.status === 202) await reload();
    else if (shown.current === asked) setError(refineErrorText(r.status, r.body));
    setPosting(false);
    return r.status === 202;
  }

  async function run(what: "approve" | "render" | "undo", fn: () => Promise<unknown>) {
    const asked = reportId;
    setWorking(what);
    setActionError(null);
    try {
      await fn();
      await reload();
    } catch (e) {
      if (shown.current === asked) setActionError((e as Error).message);
    } finally {
      setWorking(null);
    }
  }

  const approve = () => run("approve", async () => {
    if (!reportId) return;
    const m = await api.approveStoryline(reportId);
    onBuilt?.(); // the inbox drops its `Review storyline` row
    if (shown.current !== reportId) return;
    setManifest(m);
    announce("The deck is built.");
  });
  const render = () => run("render", async () => {
    if (!reportId) return;
    const m = await api.renderReport(reportId);
    if (shown.current !== reportId) return;
    setManifest(m);
    announce("PPTX and PDF are re-rendered.");
  });
  const undo = () => run("undo", async () => {
    if (!reportId || !kind) return;
    const r = await api.refineWrite(`/api/refine/${kind}/${encodeURIComponent(reportId)}/undo`);
    if (r.status !== 200) throw new Error(refineErrorText(r.status, r.body));
    announce("Last turn undone.");
  });

  /** A clicked finding: its slide opens in the Deck tab, with **Ask agent to fix** above it. */
  const pick = (f: Finding) => {
    setPicked(f);
    setTab("deck");
    setShow({ slide: f.slide + 1 });
  };

  return {
    reportId, manifest, storyline, html, findings, sources, turns: all, kind, running, loadError, error, actionError, working,
    tab, setTab, show, picked, pick,
    /** The composer is closed while a turn runs, while one is sent, and while the report has nothing to chat about. */
    busy: posting || running || working !== null || kind === null,
    send, approve, render, undo,
    changed: turns ? refineChanged(turns.deck) : [],
  };
}

const Chip = ({ status }: { status: string }) => <span className={`status-pill status-${status}`}>{chipLabel(status)}</span>;

/** A Present thread's stream: the header with its token count, the gate or the re-render banner, then every turn. */
export function PresentStream({ p, canEdit }: { p: Present; canEdit: boolean }) {
  const { manifest: m, turns, loadError, actionError, working } = p;
  if (!m) return loadError ? <p className="error-text" role="alert">{loadError}</p> : <p className="muted">Loading…</p>;
  const undoable = canEdit && p.kind !== null && turns.some((t) => t.kind === p.kind && t.status === "done");
  return (
    <>
      <div className="present-head">
        <h2 className="refine-title">{m.title || m.report_id}</h2>
        <p className="agent-meta"><Chip status={presentChip(m.status)} /> <span className="muted">{tokensLine(m)}</span></p>
      </div>
      {loadError && <p className="error-text" role="alert">{loadError}</p>}
      {(m.status === "pending" || m.status === "planning") && <p className="muted" role="status">Gathering sources and drafting the storyline…</p>}
      {m.status === "failed" && <p className="error-text">{m.error ?? "The deck could not be made."}</p>}
      {m.status === "storyline_ready" && canEdit && (
        <div className="card present-bar">
          <p>Review the storyline in the stage, ask for changes below, then build the deck.</p>
          <button type="button" disabled={working !== null || p.running} onClick={() => void p.approve()}>
            {working === "approve" ? "Building…" : "Approve & Build"}
          </button>
        </div>
      )}
      {m.deck_edited_since_render && (
        <div className="card present-bar present-banner">
          <p>The deck changed since PPTX and PDF were made.</p>
          {canEdit && (
            <button type="button" disabled={working !== null || p.running} onClick={() => void p.render()}>
              {working === "render" ? "Re-rendering…" : "Re-render PPTX & PDF"}
            </button>
          )}
        </div>
      )}
      {actionError && <p className="error-text" role="alert">{actionError}</p>}
      {turns.length > 0 && (
        <ol className="agent-calls" aria-label="Turns">
          {turns.map((t) => (
            <li key={`${t.kind}:${t.turn_id}`} className="ask-turn">
              <p className="ask-question"><span className="refine-who">{t.kind === "storyline" ? "Storyline" : "Deck"}</span> {t.message}</p>
              <div className="ask-card refine-reply">
                {t.status === "running" ? <p className="muted" role="status">Working…</p>
                  : t.status === "failed" ? <p className="error-text">{t.error ?? "The change failed."}</p>
                  : <p>{t.reply}</p>}
                {t.status === "undone" && <p><span className="chip refine-undone">undone</span></p>}
                {t.status !== "running" && refineResultLines("deck", t).map((line, i) => <p key={i} className="muted refine-line">{line}</p>)}
              </div>
            </li>
          ))}
        </ol>
      )}
      {undoable && (
        <div className="refine-undo">
          <button type="button" className="secondary" disabled={working !== null || p.running} onClick={() => void p.undo()}>
            {working === "undo" ? "Undoing…" : "Undo last turn"}
          </button>
        </div>
      )}
    </>
  );
}

/** The stage of a Present thread: Storyline, Deck, Findings and Sources. `onFix` puts a finding's fix in the composer. */
export function PresentStage({ p, canEdit, idPrefix, head, onFix }: {
  p: Present; canEdit: boolean; idPrefix: string; head?: ReactNode; onFix: (text: string) => void;
}) {
  const label = PRESENT_TABS.find((t) => t.id === p.tab)!.label;
  return (
    <>
      <div className="agent-side-head">
        <StepTabs label="Stage" tabs={PRESENT_TABS} active={p.tab} onSelect={(t) => p.setTab(t as PresentTab)} />
        {head}
      </div>
      <div id={`${idPrefix}-panel`} role="tabpanel" aria-label={label}>
        {p.tab === "storyline" ? <StorylineTab storyline={p.storyline} />
          : p.tab === "deck" ? <DeckTab p={p} canEdit={canEdit} onFix={onFix} />
          : p.tab === "findings" ? <FindingsTab p={p} canEdit={canEdit} onFix={onFix} />
          : <SourcesTab sources={p.sources} />}
      </div>
    </>
  );
}

function StorylineTab({ storyline }: { storyline: Storyline | null }) {
  if (!storyline) return <p className="muted">The storyline shows here once the sources are gathered.</p>;
  return (
    <>
      {storyline.answer && <p className="present-answer">{storyline.answer}</p>}
      {(storyline.figures ?? []).length > 0 && (
        <dl className="present-figures">
          {(storyline.figures ?? []).map((f, i) => <div key={i}><dt>{f.label}</dt><dd>{f.value}</dd></div>)}
        </dl>
      )}
      <ol className="present-slides" aria-label="Storyline slides">
        {storyline.slides.map((s, i) => (
          <li key={i} className="card present-slide">
            <span className="muted">Slide {i + 1}</span>
            <h3>{s.headline}</h3>
            {s.purpose && <p className="muted">{s.purpose}</p>}
          </li>
        ))}
      </ol>
    </>
  );
}

/** The clicked finding and **Ask agent to fix**, which puts `Fix slide <n>: <message>` in the composer. */
function FixBar({ p, canEdit, onFix }: { p: Present; canEdit: boolean; onFix: (text: string) => void }) {
  const f = p.picked;
  if (!f || !canEdit) return null;
  return (
    <div className="present-fix">
      <p>{findingSlide(f)}: {f.message}</p>
      <button type="button" className="secondary" onClick={() => onFix(fixPrompt(f))}>Ask agent to fix</button>
    </div>
  );
}

function DeckTab({ p, canEdit, onFix }: { p: Present; canEdit: boolean; onFix: (text: string) => void }) {
  const [error, setError] = useState<{ file: string; message: string } | null>(null);
  const m = p.manifest;
  if (!m?.has_deck) return <p className="muted">The deck shows here once you approve the storyline.</p>;
  const download = (file: string) => {
    setError(null);
    return downloadFile(api.reportDownloadUrl(m.report_id, file), file).catch((e: Error) => setError({ file, message: e.message }));
  };
  // As in Report Builder: a slide the fit ladder flagged blocks the download until a person accepts it.
  const review = error ? reviewSlide(error.message) : null;
  return (
    <>
      <div className="toolbar present-deck-actions">
        {canEdit && (
          <button type="button" disabled={p.working !== null || p.running} onClick={() => void p.render()}>
            {p.working === "render" ? "Re-rendering…" : "Re-render"}
          </button>
        )}
        <button type="button" className="secondary" onClick={() => download("output.pptx")}>Download PPTX</button>
        <button type="button" className="secondary" onClick={() => download("output.pdf")}>Download PDF</button>
        <a className="button-link" href={`#/reporting/${encodeURIComponent(m.report_id)}`}>Open in Report Builder</a>
      </div>
      {error && (
        <p className="error-text" role="alert">
          {review === null ? error.message : `Slide ${review} needs review.`}{" "}
          {review !== null && canEdit && (
            <button type="button" className="secondary" onClick={() => void api.approveSlide(m.report_id, review).then(() => download(error.file),
              (e: Error) => setError({ file: error.file, message: e.message }))}>
              Approve slide {review}
            </button>
          )}
        </p>
      )}
      <FixBar p={p} canEdit={canEdit} onFix={onFix} />
      <DeckView key={m.report_id} html={p.html} changed={p.changed} show={p.show} />
    </>
  );
}

function FindingsTab({ p, canEdit, onFix }: { p: Present; canEdit: boolean; onFix: (text: string) => void }) {
  const groups = findingGroups(p.findings);
  if (!p.manifest?.has_deck) return <p className="muted">Findings show here once the deck is built.</p>;
  if (groups.length === 0) return <p className="muted">No findings.</p>;
  return (
    <>
      <FixBar p={p} canEdit={canEdit} onFix={onFix} />
      {groups.map((g) => (
        <section key={g.stage} aria-labelledby={`present-findings-${g.stage}`}>
          <h3 id={`present-findings-${g.stage}`} className="agent-stage-h">{g.stage}</h3>
          <ul className="present-findings">
            {g.items.map((f, i) => (
              <li key={i}>
                <button type="button" className="link-button" onClick={() => p.pick(f)}>
                  {findingSlide(f)}
                </button>{" "}
                <span className="mono muted">{f.rule}</span> {f.message}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  );
}

function SourcesTab({ sources }: { sources: PresentationSources | null }) {
  if (!sources) return <p className="muted">The sources show here once they are gathered.</p>;
  return (
    <>
      <h3 className="agent-stage-h">Runs</h3>
      {sources.run_refs.length === 0 ? <p className="muted">None.</p> : <ul>{sources.run_refs.map((r) => <li key={r} className="mono">{r}</li>)}</ul>}
      <h3 className="agent-stage-h">Datasets</h3>
      {sources.datasets.length === 0 ? <p className="muted">None.</p> : <ul>{sources.datasets.map((d) => <li key={d.dataset_id}>{datasetLine(d)}</li>)}</ul>}
      <h3 className="agent-stage-h">Notes</h3>
      {sources.notes ? <pre className="agent-wrap present-notes">{sources.notes}</pre> : <p className="muted">None.</p>}
      <h3 className="agent-stage-h">Images</h3>
      {sources.images.length === 0 ? <p className="muted">None.</p> : <ul>{sources.images.map((n) => <li key={n}>{n}</li>)}</ul>}
    </>
  );
}

/** The settings and attachments of a new Present thread; the brief is the composer's text. */
export type PresentDraft = Omit<PresentationIn, "prompt" | "source">;
export const EMPTY_DRAFT: PresentDraft = {};

const PROFILES = ["executive", "client_pitch", "committee", "workshop"] as const;
const PURPOSES = ["recommendation", "review", "process", "briefing"] as const;

/** The controls above the composer in `Present` mode: Profile, Purpose, Theme, Template (only if templates exist) and
 * `+ Attach` (runs, CSV/XLSX, images). */
export function PresentControls({ draft, onChange, disabled }: { draft: PresentDraft; onChange: (d: PresentDraft) => void; disabled: boolean }) {
  const [templates, setTemplates] = useState<TemplateStyleProfile[]>([]);
  const [runs, setRuns] = useState<RunManifest[]>([]);
  const [attaching, setAttaching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => {
    api.listReportTemplates().then((r) => setTemplates(r.templates), () => setTemplates([]));
    listAllRuns().then((rs) => setRuns(rs.filter((r) => r.status === "completed")), () => setRuns([]));
  }, []);
  const runRefs = draft.run_refs ?? [];
  const datasets = draft.datasets ?? [];
  const images = draft.images ?? [];

  async function attach(files: FileList | null) {
    if (!files) return;
    setAttaching(true);
    setError(null);
    let next = { ...draft };
    try {
      for (const f of [...files]) {
        const k = attachKind(f.name);
        if (k === "dataset") {
          const d: QuantitativeDataset = await api.uploadReportDataset(f);
          next = { ...next, datasets: [...(next.datasets ?? []), d] };
        } else if (k === "image") {
          const { image_id } = await api.stageReportImage(f);
          next = { ...next, images: [...(next.images ?? []), { image_id, name: imageName(f.name), alt: "" }] };
        } else {
          throw new Error(`${f.name}: attach a CSV, XLSX, PNG or JPEG file.`);
        }
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      onChange(next);
      setAttaching(false);
      if (file.current) file.current.value = "";
    }
  }

  const pick = <K extends keyof PresentDraft>(key: K) => (e: { target: { value: string } }) =>
    onChange({ ...draft, [key]: e.target.value || null });
  return (
    <div className="present-controls">
      <label>Profile
        <select value={draft.profile ?? ""} disabled={disabled} onChange={pick("profile")}>
          <option value="">Default</option>
          {PROFILES.map((v) => <option key={v} value={v}>{v.replace("_", " ")}</option>)}
        </select>
      </label>
      <label>Purpose
        <select value={draft.purpose ?? ""} disabled={disabled} onChange={pick("purpose")}>
          <option value="">Default</option>
          {PURPOSES.map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
      </label>
      <label>Theme
        <select value={draft.theme ?? "light"} disabled={disabled} onChange={pick("theme")}>
          <option value="light">light</option>
          <option value="dark">dark</option>
        </select>
      </label>
      {templates.length > 0 && (
        <label>Template
          <select value={draft.template_id ?? ""} disabled={disabled} onChange={pick("template_id")}>
            <option value="">House</option>
            {templates.map((t) => <option key={t.template_id} value={t.template_id}>{t.source_filename}</option>)}
          </select>
        </label>
      )}
      <details className="present-attach">
        <summary>+ Attach</summary>
        <label>Files (CSV, XLSX, PNG, JPEG)
          <input ref={file} type="file" multiple accept=".csv,.xlsx,.png,.jpg,.jpeg" disabled={disabled || attaching}
            onChange={(e) => void attach(e.target.files)} />
        </label>
        {runs.length > 0 && (
          <label>Run
            <select value="" disabled={disabled} onChange={(e) => e.target.value && !runRefs.some((r) => r.ref_id === e.target.value)
              && onChange({ ...draft, run_refs: [...runRefs, { kind: "run", ref_id: e.target.value }] })}>
              <option value="">Add a completed run…</option>
              {runs.map((r) => <option key={r.run_id} value={r.run_id}>{r.run_type} {r.run_id}</option>)}
            </select>
          </label>
        )}
      </details>
      {(runRefs.length > 0 || datasets.length > 0 || images.length > 0) && (
        <ul className="present-attached" aria-label="Attached">
          {runRefs.map((r) => <li key={`r:${r.ref_id}`}>Run {r.ref_id}</li>)}
          {datasets.map((d) => <li key={`d:${d.dataset_id}`}>{d.name}</li>)}
          {images.map((i) => <li key={`i:${i.image_id}`}>{i.name}</li>)}
          <li><button type="button" className="link-button" disabled={disabled} onClick={() => onChange({ ...draft, run_refs: [], datasets: [], images: [] })}>Clear</button></li>
        </ul>
      )}
      {attaching && <p className="muted" role="status">Attaching…</p>}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}
