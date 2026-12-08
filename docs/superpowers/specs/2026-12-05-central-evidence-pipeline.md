# Central evidence pipeline: one stored document index and one evidence service for every workspace

Status: Approved, 2026-12-05 (self-approved under the standing spec rule after spec-critic rounds 1–6; owner decisions of 2026-12-05 22:29 Berlin).
Slug: `central-evidence-pipeline`
Risk: slice 2 `risk:high` (new tables, one Alembic revision); every other slice `risk:normal`.
Size: L as a feature, delivered as seven slices of size S or M (see `## Slices`).
Basis: the owner's point (2) of 2026-12-05 21:33 Berlin ("eine zentrale Extraktions-Pipeline, die die Grundlage für
alle Workspaces und Funktionen ist"), the ChatGPT/Codex plan he shared (saved as
`/mnt/project-files/extraction-pipeline/chatgpt-plan.txt`), the assessment doc
https://claude.ai/artifact/PWgBbQ2cBmnEBv2wSfVAit, and his answers of 2026-12-05 22:29 Berlin: scope is every
workspace; AI first pass plus his sample for the reference set; a run profile without PyTorch first; this thread owns
the document layer, the evidence service and (in a later spec) the one LLM client; the architecture thread owns the
run-trace tables and the Alembic order.

## In two sentences

Every company document is cut into sections and chunks once, stored in Postgres with a full-text index and vectors,
and one function, `find_evidence`, returns cited passages from it to Argus, R&D Lab, the Research Desk and the
StewardIQ research agent. On top, R&D Lab stops excluding companies without evidence, ranks its work by a budget, and
asks Argus for single missing fields within a budget.

## Decisions for the owner

1. **Full-text configuration.** Default taken: Postgres `simple` text search configuration (no stemming, the same for
   English and German).
2. **Section role.** Default taken: a section's role is its heading, normalised by a fixed rule (see
   `## Section roles`). No model, no hand-made vocabulary.
3. **Reserved document-wide places.** Default taken: with the section map on, `max(2, k // 4)` of the `k` passages
   come from outside the ranked sections.
4. **Verdict without evidence.** Default taken: a company with documents but no matching evidence, or one beyond the
   deep-check budget, gets `uncertain` with confidence 0.0, never `exclude`. An `exclude` needs evidence (today: the
   revenue path's `none` band).
5. **Below the funnel thresholds.** Default taken: after slice 4 the funnel orders pairs and no longer screens them
   out; only `deep_check_budget` stops a pair from reaching the debate.
6. **RFP stays on its own path.** RFP reference documents belong to the house, not a company; they keep today's
   retrieval. Moving them is a follow-up once `find_evidence` takes document ids.

## Why

Every workspace reads company documents, but each does it on its own. On `origin/main` `8d7982e`:

- Argus (`arp/extraction/field_graph.py`), the R&D Lab match graph (`arp/research/match_graph.py`), the funnel
  (`arp/research/funnel.py`), the Research Desk (`arp/research_desk/turn.py`) and the StewardIQ research agent
  (`arp/domains/stewardiq/agents/research_agent.py`) call `chunk_document(...)` and cut the documents again on every
  call, in memory.
- Parsed text and the document tree (`arp/ingestion/doc_tree.py`) live in SQLite (`content.db`); BM25 lives in a
  per-process cache (`arp/retrieval/index_cache.py`); `chunk_embeddings` (pgvector) is keyed by a `chunk_id` that no
  table describes.
- The funnel scores its own three-sentence passages, then the debate gets a different evidence list.
- `_finalize_no_evidence` and `_finalize_screened_out` in `match_graph.py` store `exclude` with confidence 1.0 (0.5
  with a structural flag) when a company has documents but no matching chunk, or when the funnel screens it out.
- When extractor and verifier end up on the same model (`FallbackLLMClient` moves both to Gemini), nothing marks the
  field.
- The revenue resolver reaches into Argus through `extract_schema_fields`, which calls the private `_extract_company`,
  with no budget per run.

## Goals

- G1: each document is sectioned, chunked and embedded once and stored in Postgres.
- G2: one evidence function with the same answer shape for every caller, with explicit stages and fallbacks.
- G3: the section map is always stored; using it is a per-request choice; the whole document keeps reserved places.
- G4: confirmed values teach the section map where a field is found; hits are not an input to verification,
  grounding or review routing (they only reorder evidence).
- G5: no R&D Lab `exclude` without evidence.
- G6: the funnel orders work; a run-wide budget limits the expensive check.
- G7: R&D Lab requests single fields from Argus through a public function within a run budget.
- G8: a field whose extractor and verifier ran on the same model goes to review.

## Not in this spec

- Importing the 10,697 SEC filings from the Codex run (Drive folder "SEC-Archive und Katalog"): own spec once the
  upload is complete.
- One LLM client (`arp/llm` + `arp/platform/llm`, handoff item P2.1): own spec after this one.
- Run-trace tables (Run, ModelCall, VerificationCheck): built by the architecture thread. Until then this spec writes
  into the existing run trace and step counts.
- The Schema Workbench branch `codex/schema-workbench` (7301904): its own PR, merged before slice 4.
- Calibrating funnel thresholds and the reference set: after slice 4, with the owner's sample review.
- OCR and table-model changes for PDFs; RFP reference documents and Research Desk uploads; the other `chunk_document`
  callers (`extraction/pre_steps.py`, `research/authority_taxonomy/extract.py`, `research/stock_inference/profile.py`,
  `research/taxonomy_sources/authority_extraction.py`, `research/taxonomy_sources/news_mining.py`,
  `api/routers/documents.py`): follow-ups.

## Section roles

A section's `role` is its heading with this rule applied, in order:

1. Lower-case it.
2. Remove one leading label: an optional word `item`, `note`, `part`, `section`, `chapter`, `anhang` or `abschnitt`,
   then a number (digits with optional dots, or a roman numeral from i to xx), then an optional single letter (`7A`),
   and then the characters `.`, `:`, `)`, `-`, `–`, `—` and spaces that follow. The label counts only when the
   character right after the number (or after that letter) is `.`, `:`, `)`, whitespace, `–`, `—`, or `-` followed by
   whitespace or the end of the heading. So `X-Ray` keeps its `x` and `Item 1-Business` keeps its label and becomes `item business` (the digit
   goes in step 3).
3. Replace every run of characters that are not letters (any alphabet, umlauts included) with one space; trim.
4. Empty result: `untitled`.

Ordinals count from 0 in document order. When there is non-empty text (after trimming whitespace) before the first
heading, it forms section ordinal 0 with heading `""`, `heading_path` `[]` and role `untitled`; otherwise ordinal 0 is
the first heading's section. Headings are the ones `arp/ingestion/outline.py` detects (markdown `#` heading lines in the parsed text). Each span
in the document's `table_spans` (`SourceDocument.table_spans`) is its own section
with `kind` `table`, the enclosing heading's `heading_path` and `role`, and splits that heading's text around it; every
other section has `kind` `text`.

`document_chunks.company_id` is the indexed `SourceDocument.company_id` (for a `documents` registry row its
`company_id` UUID as a string, not `universe_id`). Run ordering by `company_id` uses `CompanyRef.company_id`. CLI
`--company <ref>` accepts a UUID, ticker or universe id and resolves it to the registry UUID.

## Design

### Stored index (slice 2)

Three new tables in one Alembic revision, idempotent like the others. Revision id `0011_document_index`; its
`down_revision` is the newest revision on `main` when the slice merges (expected `0010`, reserved by the data-model
thread). If `0009`/`0010` are not on `main` when slice 2 is ready, the builder stops with `factory:blocked` and asks;
the chain stays linear with one head.

- `document_sections`: `section_id` (`sec_<content_key>_<parser_version>_<ordinal>`), `content_key`,
  `parser_version`, `ordinal`, `heading`, `heading_path` (JSONB list), `role`, `level`, `kind` (`text` or `table`),
  `char_start`, `char_end`, `page_start`, `page_end`. Unique on (`content_key`, `parser_version`, `ordinal`). Sections
  come from `arp/ingestion/outline.py`'s entries.
- `document_chunks`: `chunk_id` (primary key, `chk_<doc_id>_<parser_version>_<chunker_version>_<char_start>_<char_end>`), `doc_id`, `company_id`, `doc_type`,
  `content_key`, `parser_version`, `chunker_version`, `section_id`, `char_start`, `char_end`, `page`, `token_count`,
  `text` (the bare document span), and a generated `tsv` column (`to_tsvector('simple', text)`) with a GIN index.
- `section_hits`: `hit_id`, `field_id`, `doc_type`, `role`, `doc_id`, `section_id`, `observation_id`, `created_at`.
  Insert-only.

Chunk rule (chunker version `1`): chunks never cross a section boundary; no overlap; text is split at sentence ends so
that the embedded string `" > ".join(heading_path) + "\n" + text` is at most 128 tokens of the tokenizer of
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (the model in `arp/core/model_registry.py`), counting
the two special tokens `[CLS]` and `[SEP]` (`token_count` includes them); a table
section is split at line (row) boundaries the same way; a single sentence or row above the limit is cut at the token
limit. A section's chunks tile its span from `char_start` to `char_end` with no gaps: whitespace between sentences
belongs to the chunk before it, and the heading line belongs to the section's first chunk. `chunk_document` itself is
unchanged.

Indexing lives in `arp/retrieval/index.py`: `index_documents(documents: list[SourceDocument], settings, *, embed:
bool) -> IndexCounts`. It indexes the given documents by `doc_id`, whether or not they are rows of the `documents`
registry (golden-set and Research Desk documents are not). Every insert is `ON CONFLICT DO NOTHING`, so concurrent
calls for the same document are safe. The CLI and every caller use it.

Document identity: a document's `content_key` and `parser_version` are the ones on its `SourceDocument`; a null
`content_key` becomes the sha256 hex of `full_text`, a null `parser_version` becomes `none`. For a registry row (CLI),
the parser version is the newest one the content store holds for that `content_key`; with none cached the CLI parses
the document with its source's own parser (`parser_version()` for local files, `_edgar_parser_version()`,
`esef_parser_version()`) and uses that version. Callers load documents through the same content store, so a caller's
`SourceDocument` and the CLI arrive at the same (`doc_id`, `parser_version`) and the skip rule matches.

`arp documents index [--company <ref>]... [--all] [--no-embed]`: iterates the `documents` registry (all rows, or the
named companies). For each `doc_id` it skips the document when `document_chunks` already holds rows for that `doc_id`,
`parser_version` and chunker version. Otherwise it reads the parsed text through the content store (parsing it first
when the cache has none), writes sections (once per `content_key` and `parser_version`) and chunks, and, unless
`--no-embed`, stores a vector per new chunk in `chunk_embeddings` with `embed_model` `minilm`. A document that cannot be
read is counted as unreadable. Last stdout line:
`indexed <d> documents, <s> sections, <c> chunks (<u> unchanged, <r> unreadable)`.

API: `GET /api/documents/{doc_id}/sections` → list in ordinal order; each entry has `section_id`, `role`,
`heading_path`, `page_start`, `page_end`, `char_start`, `char_end`, `chunk_count` (chunks of this `doc_id` in it),
`confirmed_hits` (`section_hits` rows of this `doc_id` and section). A `doc_id` not in `documents` → 404; a known
document that is not indexed → 200 `[]`.

### Evidence service (slice 3)

`arp/retrieval/evidence.py` (shared kernel, importable by every domain; not re-exported through `arp.platform`):

```python
def find_evidence(req: EvidenceRequest, settings: Settings) -> EvidencePackage

class EvidenceRequest(BaseModel):
    company_id: str | None = None   # exactly one of company_id and doc_ids
    doc_ids: list[str] | None = None   # search only these indexed documents
    query: str
    keywords: list[str] = []
    doc_types: list[str] = []
    field_id: str | None = None
    section_map: bool = True
    k: int = 8
    profile: Literal["fulltext", "lean", "rerank"] | None = None   # None: settings.evidence_profile
    context_chars: int = 3500
    spread: bool = False   # drop a chunk within context_chars // 3 of a better one in the same section (Argus sets it)
```

Stage names, in order: `sections`, `fulltext`, `vector`, `fuse`, `rerank`. `stages` lists the stages that ran; a stage
that did not run is absent.

1. `sections` (only with `section_map` true): with `field_id` set and at least one `section_hits` row for that field
   and one of the requested `doc_types` (any `doc_type` when none is requested), the ranked sections are the
   company's sections, in its documents of the requested `doc_types` (all its documents when none is requested),
   whose role has such hits, ordered by hit count. When no such section exists, or `field_id` is unset, or there are
   no hits, the ranked sections are the 3 sections whose best chunk has the highest `fulltext` score.
2. `fulltext` (always runs; it defines the candidates): the chunks whose `tsv` matches a `to_tsquery('simple', ...)` that OR-joins every
   content word of `query` and every single-word keyword (a multi-word keyword becomes a phrase `a <-> b`; stopwords such as
   `the`, `for`, `der`, and one-letter words are not content words). The score is BM25 (k1 1.5, b 0.75, inverse document frequency from the
   searched documents' chunks) over the keywords' words at weight 1 and the query's other words at weight 0.05; with no
   keywords the query's words weigh 1. (Amended after the retrieval-recall gate: `ts_rank_cd` over every word, stopwords included, scored
   26.5% recall@12 against the gate's 70.1%.) Chunks with score 0 are dropped. Only these
   chunks are candidates for every later stage; a chunk that shares no word with the query or keywords is never
   returned. An empty package (no passages) is what callers call "no matching evidence".
3. `vector`: cosine similarity between the query, embedded with MiniLM (`embeddings.embed_texts`), and the stored
   `minilm` vectors of the candidate chunks (`settings.embed_model` is ignored by `find_evidence`). When no candidate
   has a stored vector, `vector` and `fuse` are skipped and `fallbacks` gets `vector_unavailable`.
4. `fuse`: reciprocal-rank fusion of the `fulltext` and `vector` rankings, k = 60, the `fulltext` ranking weighing 0.5 and the `vector` ranking 1.
5. `rerank` (profile `rerank` only): `arp.retrieval.rerank._score(query, texts)` on the top 30 fused chunks; the
   chunks below the top 30 follow the reranked ones in `rrf` order with `scores.rerank` null.

Output order: with ranked sections, first up to `k - max(2, k // 4)` passages from chunks inside them, then the rest
from outside them, each group in final-score order (rerank, else fuse, else fulltext); without the section map, the
top `k` in final-score order. When the ranked sections yield fewer than `k - max(2, k // 4)` passages, passages
from outside them fill up to `k`. A chunk is never returned twice. Fewer passages than `k` in total is fine.

Profiles (setting `evidence_profile`, env `ARP_EVIDENCE_PROFILE`, default `lean`):

| Profile | Stages | Needs |
| --- | --- | --- |
| `fulltext` | sections, fulltext | Postgres for search; indexing still needs the MiniLM tokenizer (`embeddings` extra, `tokenizer.json`) to cut chunks |
| `lean` | sections, fulltext, vector, fuse | the ONNX MiniLM model (`fastembed`), no PyTorch |
| `rerank` | all five | plus the BGE reranker |

Amendment 2026-12-06 (slice 2 review): chunking counts tokens with the MiniLM tokenizer, so `index_documents` and `arp documents index` need the `embeddings` extra under every profile, `--no-embed` included; `backend/scripts/jupyter_models.py` fetches `tokenizer.json` with the embed model. The profile decides the stages; `hybrid_retrieval_enabled`,
`rerank_enabled` and `small_to_big_enabled` do not affect `find_evidence`. The embedding and rerank calls go through
module attributes (`embeddings.embed_texts`, `rerank._score`). For tests outside the process, the environment
variable `ARP_EVIDENCE_FAIL` (comma list of `vector`, `rerank`) makes the named call raise `RuntimeError`. When
`embed_texts` raises, `vector` and `fuse` are
skipped and `fallbacks` gets `vector_unavailable`; when `_score` raises, `rerank` is skipped and `fallbacks` gets
`rerank_unavailable`.

`EvidencePackage`: `profile`, `section_map` (bool), `stages`, `fallbacks`, `passages`. Each passage: `chunk_id`,
`doc_id`, `doc_type`, `section_id`, `role`, `heading_path`, `page`, `char_start`, `char_end`, `text` (the stored span),
`context_char_start`, `context_char_end` (a window of at most `context_chars` characters in total, centred on the
chunk and clipped to its section; width cut off by a section boundary goes to the other side, for prompts that need
more than the chunk), `scores` (`fulltext`, `vector`, `rrf`,
`rerank`; `null` for a stage that did not run).

`Citation` (`arp/schemas/common.py`) gains `chunk_id: str | None`, set by grounding to the `document_chunks` row whose
span contains the start of the matched quote.

CLI: `arp evidence search --company <ref> --query "<text>" [--keyword <kw>]... [--doc-type <t>]... [--field <id>]
[--section-map on|off] [--k <n>] [--profile <p>] [--json]`. `--json` prints the `EvidencePackage` as JSON.

### Who calls it

| Slice | Caller | Change |
| --- | --- | --- |
| 3 | `field_graph.field_evidence` and so all its callers: the Argus run, the R&D Lab match graph's `_select_evidence`, `extraction/plan_extraction.py::plan_evidence`, `review/quality.py`, `golden_set/retrieval.py` | `field_evidence` itself calls `index_documents` on the documents it is given, then `find_evidence` (see the Argus row below); the prompt gets each passage's context span; `explain["scores"]` is filled from `passage.scores`, `explain["near_misses"]` from the chunk ids ranked `k+1` to `k+5` (keys as today) |
| 4 | R&D Lab match graph and funnel | the R&D query and keywords below replace the field-shaped request; one package per company × activity; the funnel scores exactly its passages; the debate gets the same passages |
| 5 | Research Desk (company documents), StewardIQ research agent | `find_evidence` replaces `chunk_document` + `select_relevant_chunks` |

Every caller first calls `index_documents` on all the `SourceDocument`s it loaded for the company (Argus: before
`route_documents`) (embedding only when the active
profile is `lean` or `rerank`), then calls `find_evidence` with `doc_ids` = those documents' ids. What each one sends:

| Caller | `query` | `keywords` | `doc_types` | `field_id` | `k` |
| --- | --- | --- | --- | --- | --- |
| Argus | field name + ` ` + description | `with_german(field.seed_keywords)` | none (`doc_ids` = the documents `route_documents` keeps, as today) | the field | `settings.evidence_max_chunks` |
| R&D Lab (one call per company × activity) | activity name + ` ` + `in_scope_description` | the funnel query's keywords when the funnel is on, else `seed_keywords` (as `_select_evidence` today) | none | none | `settings.evidence_max_chunks` |
| Research Desk | each sub-question the turn searches today | none | none | none | `QUICK_PASSAGES`, or `THOROUGH_PASSAGES` when thorough |
| StewardIQ research agent | today's keywords joined by spaces | today's keywords | none | none | `max_chunks` (12) |

R&D Lab: an empty package for a company with documents gives `evidence_status` `no_matching_chunks`, as today. Risk
themes (`phrase_hits`) call `find_evidence` the same way, then keep only passages that contain a whole seed keyword
(today's `_phrase_hit_evidence` rule).

Argus, what stays and what goes: `route_documents` and `with_german` stay. `section_filter`, `small_to_big`,
`context_headers`, `rerank_candidates`, `hybrid_retrieval_enabled` and BM25 no longer apply to `field_evidence` (the
section map and the profile replace them). A `high_risk` field whose package is empty gets the first
`settings.evidence_max_chunks` chunks of its routed documents in document order, as its `fallback_to_all` does today.
The golden set (AC-24) is the guard for this change.


Funnel stand-in (slice 4): with `ARP_STANDINS_DIR` set and a file `funnel/<company_id>__<activity_id>.json` there
(`{"rerank_max": <float or null>, "entail_positive": <float>}`), the pair's `FunnelRecord` takes those two numbers,
`best_passage` and `best_doc_id` from the first evidence passage, `passed` from the thresholds, and no funnel model is
called.

### Section-map learning (slice 6)

When `arp/db/observations.record` writes a `company_facts` row with status `auto_accepted`, `approved` or `edited`,
each of its `value_citations` whose `char_start` lies inside an indexed section of the cited document adds one
`section_hits` row (field, the document's `doc_type`, the section's `role`). `pending_review` and `held` add nothing.
Hits affect only stage `sections`.

### R&D Lab runs (slices 4 and 7)

Two new fields on the theme run request (`RunRequest`, `POST /api/themes/runs`), stored under the same keys in the run
manifest's `params`:

- `deep_check_budget: int | None = None`. With it, the run has two phases. Phase 1 (screening), for every company ×
  activity pair: documents, revenue catalogue and XBRL resolution, evidence, funnel score. Phase 2 (deep check): pairs
  sorted by `funnel.entail_positive` descending, then `funnel.rerank_max` descending, then `company_id` ascending,
  then activity order; a null value (also every value when the funnel is off and `funnel` is null) sorts last; the first `deep_check_budget` go to the debate; the rest are stored `uncertain`, confidence 0.0,
  `evidence_status` `not_assessed`, `adjudicator_rationale` `Not checked in depth: deep-check budget of <n> pairs used
  up.` Pairs the revenue path resolved, or that found no evidence, do not use the budget. Without the budget every
  pair goes on as today, apart from decision 5.
- `field_request_budget: int = 0`. Above 0 it turns on the extraction path of the revenue resolver
  (`extract_enabled`) and the run always has phase 1, with or without `deep_check_budget`. The budget counts fields.
  A missing field is a metric still `unresolved` after catalogue and XBRL that has a schema field, for a pair that
  `is_sector_relevant` lets through. At the end of phase 1, before phase 2, missing fields are allotted in the order
  (`company_id`, activity order, metric order revenue, capex, opex) until the budget is used up; each allotted field is
  requested through `arp.domains.argus.public.request_fields` and counted as one `field_request` in the run's step
  counts (`step_counts.json` in the run folder, `counts.field_request`). A field not allotted gets source
  `budget_exhausted` (added to `ExposureDataSource`). A pair whose revenue resolves from a requested field then goes
  to `finalize_from_revenue` like any revenue-resolved pair and uses no deep-check budget. The R&D intensity resolver
  (`research/rd_exposure/resolver.py`, field `rd`) also calls `request_fields`; `rd` fields come after `opex` in the
  metric order and count against the same budget.

```python
async def request_fields(
    company: CompanyRef, schema: DataPointSchema, field_ids: list[str], *,
    documents: list[SourceDocument], registry: DocumentSourceRegistry,
    llm: LLMClient, verifier_llm: LLMClient | None = None, settings: Settings,
) -> tuple[dict[str, ExtractedField | None], LLMUsage]
```

It lives in `arp/extraction/field_requests.py` and is re-exported by `arp.domains.argus.public`. It is the Argus half
of today's `extract_schema_fields`: the schema subset and the `_extract_company` call, returning the first extracted
field per id (`None` when none). `extract_schema_fields` stays in `revenue_exposure/resolver.py` with the same
signature, calls `request_fields` through the facade and keeps `to_exposure`; so neither resolver imports
`arp.extraction` and Argus never imports R&D Lab code.

### Theme Builder "No evidence" group (slice 4)

Owner's choice of 2026-12-05 23:49 Berlin (decision card): companies without any matching passage get their own
group instead of flooding "Needs me". In `frontend/src/lib/themeSteps.ts` a row is *no-evidence* when its `verdict` is
`uncertain`, `flagged_for_review` is false and `evidence_status` is `no_matching_chunks` or `no_documents`. A new chip
`No evidence` (key `no_evidence`, after `Excluded`, before `All`) counts the companies whose every row is no-evidence
and shows all their rows; those companies are left out of `Needs me` and of the step bar's Review "waiting" test.
`resultCounts` gains `no_evidence` and stops counting those companies under `uncertain`. Rows with `not_assessed` or
`flagged_for_review` stay in `Needs me`.

### Model diversity (slice 1)

After verification, a field whose provenance has both `extractor_model` and `verifier_model` set gets a check
`check_id` `model_diversity`, `layer` 5: `outcome` `fail`, `severity` `warn`, `detail`
`extractor and verifier ran on <model>` when the two are equal, else `outcome` `pass`. A failing `model_diversity`
check sends the fact to `pending_review`. No verifier call: no check. Stand-in fixtures (`ARP_STANDINS_DIR`) may carry
an optional top-level `"model"` key in a `model/<Name>.json` entry; it becomes `LLMUsage.model`, else `stand-in`. Two
usages whose model is `stand-in` are not compared (no check).

## Slices

1. **Fair verdicts, model diversity** (`risk:normal`): AC-3, AC-4, AC-5, AC-6, AC-41, AC-43, AC-52. Slice 1 already
   changes `_finalize_no_evidence` to `uncertain`; AC-1 and AC-45 are checked from slice 4 on, once evidence comes
   from `find_evidence`. Touches
   `arp/extraction` (golden set runs).
2. **Stored index** (`risk:high`): AC-7 to AC-14, AC-46, AC-51.
3. **Evidence service + Argus**: AC-15 to AC-24, AC-49, AC-50, AC-54.
4. **R&D Lab on the service, funnel as order, deep-check budget**: AC-1, AC-2, AC-25 to AC-28, AC-45, AC-47, AC-48, AC-55 to AC-57. After the Schema Workbench PR.
5. **Research Desk and StewardIQ on the service**: AC-29, AC-30, AC-32.
6. **Section-map learning**: AC-33 to AC-36, AC-44.
7. **Budgeted field requests**: AC-37 to AC-39, AC-42, AC-53.

AC-40 holds for every slice. Order: 1 and 2 in parallel; 3 after 2; 4, 5, 6, 7 after 3; 7 after 4.

## Acceptance

Model calls in every row are answered by `ARP_STANDINS_DIR` fixtures; the embedding model is the real ONNX MiniLM
unless a row says otherwise. "Indexed" means `arp documents index` has run for the company's documents.
"An advocate call for a pair" means a line in the stand-in folder's `calls.jsonl` with `name` `AgentOpinion`, a
`system` that starts with `You are a buy-side thematic research analyst building the case FOR`, and a `prompt` that
starts with `Company: <company name>` and contains `Activity (IN SCOPE): <activity name>`.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | Slice 4; a theme run, a company with at least one document, no chunk shares a word with the activity's query or keywords, no structural flag | the run finishes | that pair's match has `verdict` `uncertain`, `confidence` 0.0, `evidence_status` `no_matching_chunks` | holdout |
| AC-2 | Slice 4; a theme run with the funnel on (`ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=true`), a funnel stand-in file with `rerank_max` -10 and `entail_positive` 0.0 for a pair with matching evidence, no `deep_check_budget` | the run finishes | there is an advocate call for that pair; its match has `evidence_status` `selected`; no match's `adjudicator_rationale` is `screened out by funnel` | holdout |
| AC-3 | A theme run, a company with no documents | the run finishes | `verdict` `uncertain`, `confidence` 0.0, `evidence_status` `no_documents` (unchanged) | holdout |
| AC-4 | A theme run where the revenue path bands the pair `none` | the run finishes | `verdict` `exclude` (unchanged) | holdout |
| AC-5 | An extraction run; for field F the extractor and verifier fixtures both carry `"model": "gemini-3.8-flash"` | the run finishes | F's checks contain `check_id` `model_diversity`, `layer` 5, `outcome` `fail`, `severity` `warn`, `detail` `extractor and verifier ran on gemini-3.8-flash` | holdout |
| AC-41 | Same as AC-5 | `record` writes F | F's `company_facts` row has status `pending_review` | holdout |
| AC-6 | Same run, extractor fixture `"model": "gemini-3.8-flash"`, verifier fixture `"model": "claude-sonnet-5-5"` | the run finishes | F's checks contain `model_diversity` with `outcome` `pass` | holdout |
| AC-43 | An extraction stand-in fixture set without `"model"` keys whose extractor and verifier agree on every field and pass every other check | the run finishes | no field has a `model_diversity` check | holdout |
| AC-52 | Same as AC-43 | `record` writes the facts | every fact has status `auto_accepted` | holdout |
| AC-45 | Slice 4; a theme run with `use_sample_io` true, a company with documents, no chunk sharing a word with the activity's query or keywords, an activity whose core sectors give the company a structural share ≥ `indirect_exposure_review_threshold` (0.3) | the run finishes | `verdict` `uncertain`, `confidence` 0.0, `flagged_for_review` true | holdout |
| AC-7 | An indexed document | read every chunk row | `token_count` ≤ 128 and equals the MiniLM token count of `" > ".join(heading_path) + "\n" + text` | unit |
| AC-8 | A database at the previous head | `arp db upgrade` runs twice | both exit 0; tables `document_sections`, `document_chunks`, `section_hits` exist; `document_chunks` has a GIN index on `tsv` | holdout |
| AC-9 | The `documents` registry holds exactly 3 readable documents of two companies; the three index tables are empty | `arp documents index --all` | exit 0; last stdout line `indexed 3 documents, <s> sections, <c> chunks (0 unchanged, 0 unreadable)`, s and c equal to the row counts of `document_sections` and `document_chunks` | holdout |
| AC-10 | AC-9 done | `arp documents index --all` again | last stdout line `indexed 0 documents, 0 sections, 0 chunks (3 unchanged, 0 unreadable)`; row counts unchanged | holdout |
| AC-46 | AC-9 done | count `chunk_embeddings` rows with `embed_model` `minilm` for the new chunk ids | equals the `document_chunks` row count | holdout |
| AC-11 | An indexed document | read every chunk | the document's stored text from `char_start` to `char_end` equals `text`; the chunk's span lies inside the span of its `section_id`'s section | holdout |
| AC-12 | A document whose parsed text has non-empty text, then the markdown heading lines `# Item 1. Business`, `# Note 4 – Segment Information`, `# 3.2 Konzern-Gewinn- und Verlustrechnung`, `# ITEM 7A. QUANTITATIVE AND QUALITATIVE DISCLOSURES`, `# 12.`, `# X-Ray Systems`, each followed by body text | the document is indexed | ordinal 0 has role `untitled`; ordinals 1–6 have roles `business`, `segment information`, `konzern gewinn und verlustrechnung`, `quantitative and qualitative disclosures`, `untitled`, `x ray systems` | holdout |
| AC-13 | An indexed document | `GET /api/documents/{doc_id}/sections` | 200; one entry per section in ordinal order with keys `section_id`, `role`, `heading_path`, `page_start`, `page_end`, `char_start`, `char_end`, `chunk_count`, `confirmed_hits`; the `chunk_count`s sum to the document's chunk count | holdout |
| AC-14 | An unknown doc id | `GET /api/documents/{doc_id}/sections` | 404 | holdout |
| AC-51 | A document in `documents` that is not indexed | `GET /api/documents/{doc_id}/sections` | 200 `[]` | holdout |
| AC-15 | An indexed company whose report has the sentence `We operate 774 gas stations.` | `arp evidence search --company <ref> --query "gas stations operated" --profile fulltext --json` | exit 0; JSON `profile` `fulltext`, `stages` `["sections","fulltext"]`, the first passage's `text` contains `774 gas stations`, every passage has `scores.vector` null | holdout |
| AC-16 | Same company | search with `--profile lean --section-map off --k 8` | `stages` `["fulltext","vector","fuse"]`, `fallbacks` `[]`, at most 8 passages, no `chunk_id` twice, every `scores.rrf` not null, passages sorted by `scores.rrf` descending | holdout |
| AC-17 | Same, `ARP_EVIDENCE_FAIL=vector` | search with `--profile lean --section-map off` | exit 0; `stages` `["fulltext"]`; `fallbacks` `["vector_unavailable"]`; passages sorted by `scores.fulltext` descending | holdout |
| AC-18 | Same, `ARP_EVIDENCE_FAIL=rerank` | search with `--profile rerank --section-map off` | exit 0; `stages` `["fulltext","vector","fuse"]`; `fallbacks` `["rerank_unavailable"]`; passages sorted by `scores.rrf` descending | holdout |
| AC-19 | A company whose 3 best-ranked sections hold more than 8 matching chunks and that has matching chunks elsewhere | search with `--section-map on --k 8 --profile fulltext` | exactly 6 passages from inside those 3 sections, then 2 from outside them | holdout |
| AC-49 | A company with `section_hits` for field F in role R, whose sections of role R hold 3 matching chunks, and at least 5 matching chunks elsewhere | search with `--field F --section-map on --k 8 --profile fulltext` | 8 passages: the first 3 have role R, the next 5 do not | holdout |
| AC-50 | An indexed document whose sections are wider than 3,500 characters | search with default `context_chars` | every passage has `context_char_end - context_char_start` ≤ 3500, and both ends lie inside its section's span | holdout |
| AC-20 | Any search | read the JSON | every passage has `chunk_id`, `doc_id`, `doc_type`, `section_id`, `role`, `heading_path`, `page`, `char_start`, `char_end`, `context_char_start`, `context_char_end`, `text`, `scores`; `text` equals the stored document text at that span; `context_char_start` ≤ `char_start` and `context_char_end` ≥ `char_end` | holdout |
| AC-21 | `ARP_EVIDENCE_PROFILE` unset | search without `--profile` | `profile` `lean` | holdout |
| AC-22 | An Argus extraction run on an indexed company | the run finishes | at least one grounded citation exists, and every grounded citation of every extracted field has a non-null `chunk_id` that exists in `document_chunks` | holdout |
| AC-23 | An Argus extraction run on a company with n registry documents, none indexed | the run finishes, then `arp documents index --company <ref>` runs | its last line is `indexed 0 documents, 0 sections, 0 chunks (<n> unchanged, 0 unreadable)` | holdout |
| AC-54 | Slice 3; the golden set's in-memory documents (not in `documents`) | `arp golden-set retrieval` runs | every case gets at least one evidence passage | unit |
| AC-24 | Golden set | a PR of slice 1 or slice 3 runs CI | `arp golden-set run` exits 0 | golden |
| AC-25 | Slice 4; a theme run with `ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=true` and funnel stand-in files for every pair | the run finishes | at least one match has `funnel` not null, and for each such match `funnel.best_doc_id` equals some `evidence[i].doc_id` and `funnel.best_passage` equals the stored text of that document from `evidence[i].char_start` to `evidence[i].char_end` | holdout |
| AC-26 | Slice 4; funnel on (`ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=true`), no revenue catalogue, 4 pairs with matching evidence and funnel stand-in files with `rerank_max` null and `entail_positive` 0.9, 0.7, 0.5, 0.3, `deep_check_budget` 2 | the run finishes | there are advocate calls for the 0.9 and 0.7 pairs and none for the other 2 | holdout |
| AC-47 | Same as AC-26 | the run finishes | the 0.5 and 0.3 pairs have `verdict` `uncertain`, `confidence` 0.0, `evidence_status` `not_assessed`, `adjudicator_rationale` `Not checked in depth: deep-check budget of 2 pairs used up.` | holdout |
| AC-48 | `ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=false`, no revenue catalogue, 2 pairs (two companies, one activity) with matching evidence, `deep_check_budget` 1 | the run finishes | there is an advocate call only for the pair whose `company_id` sorts first | holdout |
| AC-27 | A theme run with `ARP_MODELS_UNIVERSE_FUNNEL_ENABLED=false`, without `deep_check_budget` | the run finishes | no match has `evidence_status` `not_assessed` | holdout |
| AC-28 | Slice 4 | read `frontend/src/api/openapi.json` | `CompanyMatch.evidence_status` allows `selected`, `no_documents`, `no_matching_chunks`, `not_assessed`; `arp__api__routers__themes__RunRequest` has `deep_check_budget` and `field_request_budget` | unit |
| AC-29 | A Research Desk question about a company's report files | the turn finishes | at least one turn source has `kind` `report`, and every such source has a `chunk_id` that exists in `document_chunks` | holdout |
| AC-30 | A StewardIQ research-agent note on an indexed company | the note is written | at least one grounded citation exists, and every grounded citation has a non-null `chunk_id` that exists in `document_chunks` | holdout |
| AC-32 | Slice 5 merged | `grep -n "chunk_document("` on `extraction/field_graph.py`, `research/match_graph.py`, `research/funnel.py`, `research_desk/turn.py`, `domains/stewardiq/agents/research_agent.py` under `backend/arp` | no hits | unit |
| AC-33 | Report A, field F's value cited in a section with role `segment information` | `record` writes F's fact as `auto_accepted` | one `section_hits` row with F, A's `doc_type`, role `segment information`; `GET /api/documents/{A}/sections` shows `confirmed_hits` 1 on that section | holdout |
| AC-34 | Same, fact written as `pending_review` | `record` | no `section_hits` row | holdout |
| AC-35 | AC-33 done; report B of A's `doc_type` (another company) has a section with role `segment information` holding a chunk whose text contains `segment` as a separate word, and a chunk with a higher `scores.fulltext` in a section of another role | `arp evidence search --company <B's company> --field F --query "revenue by segment" --doc-type <A's doc_type> --section-map on --profile fulltext --json` | the first passage's `role` is `segment information` | holdout |
| AC-36 | Same as AC-35 with `--section-map off` | search | the first passage is the chunk with the highest `scores.fulltext` | holdout |
| AC-44 | `ARP_EVIDENCE_PROFILE=fulltext`; F's document has at most `evidence_max_chunks` chunks matching F's query or keywords; `section_hits` holds hits for F in role `segment information`; an extraction of F whose value comes from the chunk with the highest `scores.fulltext` in its document, in a section with another role | the run finishes | F's fact has the same value and status as the same run with `section_hits` empty | holdout |
| AC-37 | Slice 7; a theme run with one activity, `enable_rd_exposure` false, a schema with only a revenue field for it, a revenue catalogue that covers none of three sector-relevant companies, `field_request_budget` 2 | the run finishes | `step_counts.json` has `counts.field_request` 2; the company with the highest `company_id` has `revenue_exposure.revenue.source` `budget_exhausted`, the other two do not | holdout |
| AC-38 | Same with `field_request_budget` 0 | the run finishes | `counts.field_request` absent or 0; unresolved revenue fields have source `unresolved` | holdout |
| AC-42 | Slice 7 | read `frontend/src/api/openapi.json` | `MetricExposure.source` enum includes `budget_exhausted` | unit |
| AC-39 | Slice 7 | read the code | `arp.domains.argus.public` exports `request_fields`; neither `arp/research/revenue_exposure/resolver.py` nor `arp/research/rd_exposure/resolver.py` imports from `arp.extraction` | unit |
| AC-53 | Slice 7; a theme run with a revenue catalogue, `field_request_budget` 1, one company missing the revenue field, the requested field resolving to a revenue share | the run finishes | there is no advocate call for that pair, and its `revenue_exposure.revenue.source` is `extracted` | holdout |
| AC-55 | Slice 4; results: company A one row `uncertain`/`no_matching_chunks`, company B one row `uncertain`/`no_documents`, company C one row `uncertain`/`selected`, company D one row `uncertain`/`no_matching_chunks` with `flagged_for_review` true | `chipCount(results, "no_evidence")` and `chipCount(results, "needs")` | 2 and 2 (A, B in no evidence; C, D in needs) | unit |
| AC-56 | Slice 4; results where every uncertain row is no-evidence and none is flagged | compute the step states | the Review step is `done`, not `active` | unit |
| AC-57 | Slice 4; a finished theme run with at least one no-evidence company, opened at `#/theme/<run>` | look at the chip row | a chip `No evidence` with that company count sits between `Excluded` and `All`; clicking it lists those companies; `Needs me` does not count them | evaluator |
| AC-40 | Any slice | `python3 .github/scripts/arch_guard.py --strict` | exit 0 | unit |

Must not change: AC-3, AC-4 (verdicts with no documents and with revenue evidence), AC-43 and AC-52 (stand-in runs without model
keys), AC-24 (golden set), AC-40 (layer rules), AC-36 (section map off ignores hits). Earlier rows superseded: any
holdout row that asserts `exclude` for a no-evidence pair, or `screened out by funnel` for a pair below the funnel
thresholds; the test-writer looks for them in `specs/` and `regression/` and retires them in the same change.
