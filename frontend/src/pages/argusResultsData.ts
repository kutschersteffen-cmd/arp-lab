import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { keptRuns, readEach, resultRows, type ResultRow } from "../lib/argusFlow";
import { errorDetail } from "../lib/barrier";
import type { ArgusFlow as Flow, ExtractionRecord, ReviewDecision, ReviewItem } from "../types";

const PAGE = 500;

/** A result row and the run it is reviewed in; `kept` is the date of the earlier run a skipped company's values come from. */
export type Row = ResultRow & { runId: string; kept?: string };

/** One run's value rows, its records and its decisions. */
async function runRows(runId: string): Promise<{ rows: ResultRow[]; records: ExtractionRecord[]; decisions: Record<string, ReviewDecision> }> {
  const [results, open, review] = await Promise.all([
    allResults(runId),
    api.listReviewItems(runId),
    api.getExtractionReviewDecisions(runId) as Promise<{ decisions: Record<string, ReviewDecision> }>,
  ]);
  // shortcut: Financials and TNFD records have no per-field rows here; their values are reviewed in the Review Queue until a later slice
  return { rows: resultRows(results.filter((r) => Array.isArray(r.fields)), open.items as ReviewItem[]), records: results, decisions: review.decisions };
}

/** Every result of the run: the endpoint returns at most a page at a time, and a flow may hold thousands of companies. */
async function allResults(runId: string): Promise<ExtractionRecord[]> {
  const out: ExtractionRecord[] = [];
  for (;;) {
    const page = (await api.getExtractionResults(runId, out.length, PAGE)) as { total: number; results: ExtractionRecord[] };
    out.push(...page.results);
    if (page.results.length === 0 || out.length >= page.total) return out;
  }
}

/** The flow's step 5 data, shared by the list and the detail: every value row (what needs a person first), the run's records and every decision. */
export function useResultRows(flow: Flow) {
  const runId = flow.run_id!;
  const [rows, setRows] = useState<Row[] | null>(null);
  const [inRun, setInRun] = useState<Set<string>>(new Set());
  const [decisions, setDecisions] = useState<Record<string, Record<string, ReviewDecision>>>({});
  const [error, setError] = useState("");
  const [earlierFailed, setEarlierFailed] = useState<string[]>([]);
  /** The run's own records with per-field values. */
  const [records, setRecords] = useState<ExtractionRecord[]>([]);
  /** The same plus the records of the earlier runs a kept company's values come from. */
  const [allRecords, setAllRecords] = useState<ExtractionRecord[]>([]);
  const kept = keptRuns(flow.companies, flow.repeat, flow.repeat_rows);
  const keptKey = JSON.stringify(kept);
  const load = useCallback(async () => {
    try {
      const earlier = JSON.parse(keptKey) as typeof kept;
      // a company set to "Skip, keep earlier results" has its values in its earlier run, and is reviewed there;
      // each earlier run is read once, however many of its companies are kept
      const runs = [...new Set(earlier.map((k) => k.run_id))];
      const [current, earlierRead] = await Promise.all([runRows(runId), readEach(runs, runRows)]);
      const keptRows = earlierRead.loaded.map((l) => ({ ...l.value, runId: l.runId }));
      setEarlierFailed(earlierRead.failed);
      const keptFrom = new Map(earlier.map((k) => [`${k.run_id}/${k.company_id}`, k.date]));
      const all: Row[] = [
        ...current.rows.map((r) => ({ ...r, runId })),
        ...keptRows.flatMap((k) => k.rows.flatMap((r) => {
          const date = keptFrom.get(`${k.runId}/${r.companyId}`);
          return date ? [{ ...r, runId: k.runId, kept: date }] : [];
        })),
      ];
      setRows([...all.filter((r) => r.item), ...all.filter((r) => !r.item)]);
      setInRun(new Set(current.records.map((r) => r.company_id)));
      setRecords(current.records.filter((r) => Array.isArray(r.fields)));
      setAllRecords([...current.records, ...keptRows.flatMap((k) => k.records)].filter((r) => Array.isArray(r.fields)));
      setDecisions(Object.fromEntries([[runId, current.decisions], ...keptRows.map((k) => [k.runId, k.decisions])]));
    } catch (e) {
      setError(errorDetail(e as Error));
    }
  }, [runId, keptKey]);
  useEffect(() => {
    void load();
  }, [load]);
  return { rows, inRun, decisions, error, earlierFailed, records, allRecords, load };
}
