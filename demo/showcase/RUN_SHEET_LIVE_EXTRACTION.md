# Run sheet add-on: live extraction on prepared documents (7 Dec 2026)

Extends `RUN_SHEET_V2.md`. Goal: start an extraction live and have it go straight to retrieval and the model, because the
reports are already parsed, cut into chunks and embedded in Postgres.

## What the data package holds (arp-demo-data, built 2026-12-06)

- The finished 9-company run of "Transition plan indicators" (RWE, E.ON, Engie, BASF, thyssenkrupp, Heidelberg Materials,
  NextEra, Duke Energy, Dow; reporting year 2025, 72 indicators). It is the prepared result for every scene below.
- The **stored document index** of the ten showcase companies (the nine above plus Nucor): 19 documents, 53,132 chunks
  (`document_sections`, `document_chunks`), one MiniLM vector per chunk (`chunk_embeddings`, model key `minilm`).
  The reports are the 2025 annual reports (European companies, which carry the sustainability statement) and the
  10-K filings (NextEra, Duke, Dow, Nucor).
- The vectors are MiniLM only (384 dimensions, computed locally). **No gateway embeddings are stored and none are
  needed**: evidence search reads these vectors and embeds only the question, locally, with the same MiniLM.

## Day before

1. Load the package as in `RUN_SHEET_V2.md` (reassemble, import, `import-strata`, restart). The package is 4 parts now.
2. Models: `scripts/launch_jupyter.sh models`, then `scripts/launch_jupyter.sh check` must list `ok model cache embed`.
   Without that line the question cannot be embedded; evidence search then falls back to full-text order (still works,
   a little less precise, the run records `vector_unavailable`).
3. Check that the index arrived (from `backend/`, about 5 s):

       python -m arp documents index --company RWE --company HEI --company NUE

   It must print `indexed 0 documents ... (5 unchanged, 0 unreadable)` (RWE 1, HEI 1, NUE 3). If it prints
   `indexed N documents`, it indexed them now (1 to 2 minutes per company), which also fixes it.
4. Run RWE once the evening before if you want a safety net (see L1), then leave the result in place.

## Scenes

L1 · RWE live (the sustainability statement is in the annual report). Argus → New extraction → company RWE, year 2025
→ template "Transition plan indicators" → Start. The prepared RWE result of the 9-company run shows as "extracted
before". Compare the live values with the prepared ones afterwards (`demo-data/argus/RWE_v1_comparison.md` for the
ARPv1 reference).

L2 · Heidelberg Materials live. Same steps with company HEI. Cement, so different indicators answer differently.

L3 · 10-K live (Nucor). Step 1: company NUE; step 2: attach `NUE_annual_report_2025.pdf` (already parsed, so the run does
not parse again); template "Transition plan indicators". The EDGAR 10-K text of Nucor is indexed too.

Fallback for each: the prepared results of the 9-company run.

## Why it is fast, and what to say

- Parsing and chunking are already done and stored, so the first model call comes within seconds. Evidence for a field is
  one full-text query on the stored chunks, fused with the stored vectors; a chunk is a candidate only if it matches the
  field's words.
- The prepared values were answered by Claude in a cloud session; the live run uses Gemini through the gateway, so
  values can differ. Prompts, schemas, grounding checks and review are the product's own.

## Dependency

The live run reads the stored index since PR #302 (evidence service), merged on 2026-12-06 (ca34f6f). Use a checkout of
`main` from that commit or later. Before it, a run cut the report into chunks itself and, with `ARP_EMBED_MODEL=gemini`,
embedded the candidate chunks through the gateway on the first field.

## Checked in the cloud (2026-12-06, model replaced by a stand-in)

Fresh database from the package: 53,132 chunks and vectors present, `arp documents index` prints unchanged for RWE,
HEI and NUE. RWE (5 indicators) ran through with no parsing and no indexing; HEI and NUE started the same way. Repeated on `main` ca34f6f (with #302) from a fresh import of the final package: the
RWE run read the stored chunks and vectors (full-text and vector scores in its trace), added no chunks, and finished at
once because the stand-in's answers were cached. Not
checked: real Gemini answers, real gateway, speed of a full 72-indicator run.
