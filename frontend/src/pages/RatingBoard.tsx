import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { apiMessage } from "../lib/apiError";
import { useMe } from "../lib/reviewer";
import {
  awaitingThresholds, blocker, fromApi, isFormat2, movedBetween, newDraft, previewBody, pendingRatingName, setPendingRatingName, toApi,
  type Draft, type PreviewResult, type RatingField, type RatingSummary,
} from "../lib/ratingBoard";
import { BandsAxis } from "../components/rating/BandsAxis";
import { Board } from "../components/rating/Board";
import { LiveResult } from "../components/rating/LiveResult";
import { MetricDetail } from "../components/rating/MetricDetail";
import { Palette } from "../components/rating/Palette";
import { RulesLane } from "../components/rating/RulesLane";
import { Panel, NameInput, type Edit } from "../components/rating/shared";
import { BoardProvider } from "../components/rating/dnd";

const KEEP = 100; // undo steps kept

/** The draft and the steps back to its earlier states. `tweak` changes it without a step (the middle of a drag, after `begin`). */
function useHistory(initial: Draft) {
  const [s, setS] = useState({ draft: initial, past: [] as Draft[] });
  const push = (p: typeof s, draft: Draft) => ({ draft, past: [...p.past.slice(-(KEEP - 1)), p.draft] });
  return {
    draft: s.draft,
    canUndo: s.past.length > 0,
    begin: () => setS((p) => push(p, p.draft)),
    tweak: (fn: (d: Draft) => void) => setS((p) => { const d = structuredClone(p.draft); fn(d); return { ...p, draft: d }; }),
    set: (fn: (d: Draft) => void) => setS((p) => { const d = structuredClone(p.draft); fn(d); return push(p, d); }),
    replace: (fn: (d: Draft) => Draft) => setS((p) => { const d = fn(p.draft); return d === p.draft ? p : push(p, d); }),
    undo: () => setS((p) => (p.past.length ? { draft: p.past[p.past.length - 1], past: p.past.slice(0, -1) } : p)),
  };
}

interface Loaded { ratingId: string | null; version: number | null; name: string; status: "draft" | "ratified"; draft: Draft }

function Builder({ init, fields }: { init: Loaded; fields: RatingField[] }) {
  const me = useMe();
  const client = useQueryClient();
  const history = useHistory(init.draft);
  const { draft } = history;
  const [name, setName] = useState(init.name);
  const [saved, setSaved] = useState(() => JSON.stringify([init.name, toApi(init.draft)]));
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState<PreviewResult | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [follow, setFollow] = useState<string | null>(null);
  const [openField, setOpenField] = useState<string | null>(null);
  const [mark, setMark] = useState<{ before: PreviewResult | null } | null>(null);

  const canEdit = me != null && me.role !== "viewer" && init.status === "draft";
  const waiting = awaitingThresholds(draft).length > 0;
  const settled = waiting ? null : result; // the result before a metric's thresholds exist is only there for the strip
  const settledRef = useRef<PreviewResult | null>(null);
  settledRef.current = settled;

  // the result of the draft, 300 ms after the last change
  const seq = useRef(0);
  useEffect(() => {
    const body = previewBody(draft);
    if (!body) { setResult(null); return; }
    const n = ++seq.current;
    const timer = setTimeout(() => {
      setBusy(true);
      api.previewRating(name, body).then(
        (r) => { if (n === seq.current) { setResult(r); setPreviewError(null); } },
        (e) => { if (n === seq.current) setPreviewError(apiMessage(e)); },
      ).finally(() => { if (n === seq.current) setBusy(false); });
    }, 300);
    return () => clearTimeout(timer);
    // the name does not change a result
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draft]);

  const remember = useCallback(() => setMark({ before: settledRef.current }), []);
  const edit: Edit = useMemo(() => ({
    draft,
    set: (fn) => { remember(); history.set(fn); },
    replace: (fn) => { remember(); history.replace(fn); },
    begin: () => { remember(); history.begin(); },
    tweak: history.tweak,
  // history's functions only call setState
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [draft, remember]);

  const undo = useCallback(() => { remember(); history.undo(); }, [remember]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== "z" || e.shiftKey) return;
      if (e.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      e.preventDefault();
      undo();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [undo]);

  const companies = result?.companies ?? [];
  const followed = companies.find((c) => c.issuer_ref === follow) ?? companies[0];
  const followRef = followed?.issuer_ref ?? null;
  const shown = waiting ? [] : companies; // no letters before every metric has its thresholds
  const moved = !waiting && mark?.before ? movedBetween(draft.scale, mark.before, result) : null;
  const names = useMemo(() => Object.fromEntries(fields.map((f) => [f.field_id, f.name])), [fields]);
  const stop = blocker(draft);
  const dirty = JSON.stringify([name, toApi(draft)]) !== saved;

  async function save(): Promise<{ id: string; version: number } | null> {
    setSaving(true);
    setError(null);
    try {
      const definition = toApi(draft);
      let target: { id: string; version: number };
      if (init.ratingId === null || init.version === null) {
        const created = await api.createRating(name, definition);
        client.setQueryData(["rating", created.id], created);
        setPendingRatingName("");
        target = { id: created.id, version: 1 };
        window.location.replace(`#/argus/ratings/${created.id}/v/1`);
      } else {
        await api.saveRatingVersion(init.ratingId, init.version, name, definition);
        target = { id: init.ratingId, version: init.version };
        await client.invalidateQueries({ queryKey: ["rating", init.ratingId] });
      }
      void client.invalidateQueries({ queryKey: ["ratings"] });
      setSaved(JSON.stringify([name, definition]));
      return target;
    } catch (e) {
      setError(apiMessage(e));
      return null;
    } finally {
      setSaving(false);
    }
  }

  async function ratify() {
    const target = dirty || init.ratingId === null ? await save() : { id: init.ratingId, version: init.version! };
    if (target) window.location.hash = `#/argus/ratings/${target.id}/v/${target.version}/approve`;
  }

  async function newVersion() {
    try {
      const v = await api.newRatingVersion(init.ratingId!);
      void client.invalidateQueries({ queryKey: ["rating", init.ratingId] });
      void client.invalidateQueries({ queryKey: ["ratings"] });
      window.location.hash = `#/argus/ratings/${init.ratingId}/v/${v.version}`;
    } catch (e) {
      setError(apiMessage(e));
    }
  }

  const fieldFor = (id: string) => fields.find((f) => f.field_id === id);
  const awaitingNames = awaitingThresholds(draft).map((m) => names[m.field_id] ?? m.field_id);
  return (
    <BoardProvider edit={canEdit}>
      <div className="page rb-page">
        <p className="rb-crumb"><a href="#/argus/ratings">Ratings</a> › {name || "Untitled rating"}</p>
        <div className="rb-head">
          <h1>
            <NameInput className="rb-title" label="Rating name" value={name} disabled={!canEdit} onCommit={setName} />
            {init.version !== null && <span className="rb-pill">v{init.version}</span>}
            <span className="rb-pill" data-state={init.status}>{init.status === "ratified" ? "Ratified" : "Draft"}</span>
          </h1>
          <div className="rb-actions">
            <span className="rb-dim">Following <b>{followed?.company ?? "–"}</b></span>
            {canEdit && <button type="button" className="secondary" disabled={!history.canUndo} onClick={undo} title="Ctrl+Z">Undo</button>}
            {init.ratingId !== null && init.version !== null && (
              <button type="button" className="secondary" onClick={() => void api.downloadRatingCsv(init.ratingId!, init.version!).catch((e) => setError(apiMessage(e)))}>CSV</button>
            )}
            {canEdit && <button type="button" className="secondary" disabled={stop !== null || saving || !dirty} onClick={() => void save()}>{!dirty && init.ratingId ? "Saved" : "Save draft"}</button>}
            {canEdit && <button type="button" disabled={stop !== null || saving} onClick={() => void ratify()}>Review &amp; ratify</button>}
            {init.status === "ratified" && me != null && me.role !== "viewer" && <button type="button" onClick={() => void newVersion()}>New version</button>}
          </div>
        </div>
        {canEdit && stop && <p className="rb-dim" role="status">{stop}</p>}
        {!canEdit && <p className="rb-dim" role="status">{init.status === "ratified" ? "This version is ratified and read-only. Start a new version to change it." : "You can look at this rating but not change it."}</p>}
        {error && <p className="error-text" role="alert">{error}</p>}
        <div className="rb-layout">
          <Palette fields={fields} edit={edit} covered={companies.length || null} onAdded={setOpenField} />
          <div className="rb-centre">
            <Board edit={edit} names={names} row={followed} openField={openField} onOpen={setOpenField} />
            {openField && <MetricDetail edit={edit} field={fieldFor(openField)} fieldId={openField} companies={companies} follow={followRef} />}
            <RulesLane edit={edit} fields={fields} result={settled} />
            <Panel title="Bands" hint="drag a boundary · dots are companies"><BandsAxis edit={edit} companies={shown} follow={followRef} /></Panel>
          </div>
          <LiveResult scale={draft.scale} companies={shown} follow={followRef} onFollow={setFollow} moved={moved}
            waiting={waiting ? `Set thresholds for ${awaitingNames.join(", ")}: click its strip where a threshold should go.` : null} error={previewError} busy={busy} />
        </div>
      </div>
    </BoardProvider>
  );
}

/** The Boards builder (spec rating-builder-2, slice 3): `#/argus/ratings/new` is an unsaved board, `#/argus/ratings/{id}/v/{v}` a saved version. */
export function RatingBoard({ ratingId, version }: { ratingId: string | null; version: number | null }) {
  const fields = useQuery({ queryKey: ["rating-fields"], queryFn: api.ratingFields });
  const rating = useQuery<RatingSummary>({ queryKey: ["rating", ratingId], queryFn: () => api.getRating(ratingId!), enabled: ratingId !== null });
  if (fields.isError || rating.isError) return <div className="page"><p className="error-text" role="alert">{apiMessage(fields.error ?? rating.error)}</p><p><a href="#/argus/ratings">Back to Ratings</a></p></div>;
  if (!fields.data || (ratingId !== null && !rating.data)) return <p className="muted" role="status">Loading…</p>;
  if (ratingId === null) return <Builder key="new" fields={fields.data} init={{ ratingId, version: null, name: pendingRatingName(), status: "draft", draft: newDraft() }} />;
  const v = rating.data!.versions.find((x) => x.version === version);
  if (!v) return <div className="page"><p className="error-text" role="alert">This rating has no version {version}.</p><p><a href="#/argus/ratings">Back to Ratings</a></p></div>;
  if (!isFormat2(v)) {
    return (
      <div className="page rb-page">
        <p className="rb-crumb"><a href="#/argus/ratings">Ratings</a> › {rating.data!.name}</p>
        <h1>{rating.data!.name} <span className="rb-pill">v{v.version}</span></h1>
        <p className="rb-dim">This version uses the older single-level format, which the Boards builder cannot edit. Its results stay available as a file.</p>
        <button type="button" className="secondary" onClick={() => void api.downloadRatingCsv(rating.data!.id, v.version)}>CSV</button>
      </div>
    );
  }
  return <Builder key={`${ratingId}/${v.version}`} fields={fields.data} init={{ ratingId, version: v.version, name: rating.data!.name, status: v.status, draft: fromApi(v.definition as never) }} />;
}
