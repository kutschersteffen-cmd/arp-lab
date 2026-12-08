# Agent layer, part 5: STRATA reads (document passages and company relations)

Status: Approved 2026-12-06 (self-approved after four spec-critic rounds, owner rule of 2026-11-28).
Slug: `agent-strata-reads`
Risk: `risk:normal` (no migration, no auth change, no money path, no model call).
Size: 1 slice, one PR.
Design: artifact "Einheitliches Agenten-Layer" (https://claude.ai/artifact/6VSMJszqJymuJYWmK1gXBT), slice 7 of 9.
Basis: owner decision 2026-12-05 22:44 (Berlin): STRATA capabilities "alles außer Silence audit", no prices or
valuations.

## Why

STRATA brings two kinds of data into ARP that the agent cannot read yet: the stored document index (sections and
chunks of filings, spec central-evidence-pipeline) and company relations beyond supply (ownership and power purchase
agreements, spec company-data-model). STRATA financials already reach the agent through `query_facts`, so this spec
adds no financial read. A question like "what does Nucor say about electric arc furnaces in its filings?" or "which
subsidiaries does RWE own?" should be answerable by a sandbox script and by a routed read, without a model call
inside the read.

## Who uses it

Analysts asking through `POST /api/agent/turns` (router `read` route) or Explore (sandbox code), and developers who
read the catalog at `GET /api/capabilities`.

## What exists today (v2 main 5e549ee)

- `arp/platform/agent/catalog.py`: `Capability(id, summary, domain, effect, lane, input_model, output_note,
  handler)`; `wire()` registers 17 from `arp/runtime/platform_capabilities.py`: 10 lane `sandbox` reads, 6 lane
  `plan` runs, 1 lane `router` read. `GET /api/capabilities` lists them, sandbox lane first, each lane by id.
- Sandbox reads are the `agent-semantic` routes under `/api/semantic/query/*` (`arp/api/routers/semantic.py`,
  `operation_id` = capability id); the sandbox calls them through `arp/agent/sandbox.py::PRIMITIVES` and the
  generated `am_sdk`. The Explore prompt's SDK rules are in `arp/agent/explorations.py`.
- The router (`arp/agent/router.py`) offers every catalog entry with `effect == "read"`, a lane in `READ_LANES`
  and a `handler`, and runs it through `run_read`, which fills `company_ids` from the turn's company.
- `document_sections` (section_id, heading, heading_path, page_start, ...) and `document_chunks` (chunk_id, doc_id,
  company_id, doc_type, section_id, page, text, `tsv = to_tsvector('simple', text)` with a GIN index), written by
  `arp documents index` (`arp/retrieval/index.py`). Nothing reads chunks by text today.
- `company_relations` (`arp/db/models.py::CompanyRelation`; kinds `parent_of`, `supplier_of`, `ppa_supplier_of`;
  subject_id, object_id, share_pct 0–100, effective_date, published_at), read with
  `arp/db/company_data.py::relations_at(session, as_of, kind=...)`.
- `traverse_relations` (`arp/platform/semantic/query_engine.py`) refuses a relation the registered
  `RelationSource` does not list in `traversable` with 422 `relation '<KIND>' is not traversable; traversable:
  <sorted kinds, comma-separated>`. `arp/domains/rd_lab/semantic.py::RdLabRelationSource` traverses `SUPPLIES_TO`
  (rows of kind `supplier_of`, edge supplier → customer, attribute `revenue_share` = share_pct / 100) and
  `FLOWS_TO`. The ontology (`arp/platform/semantic/ontology.py`, `_RELATIONS`) lists relation kinds with their
  attributes and store.

## Decisions

- **D1 `search_sections`.** A new sandbox-lane read (effect `read`, domain `platform`): full-text search over
  `document_chunks`. Request `SearchSectionsRequest`:
  - `query`: string, 1–200 characters, parsed with `websearch_to_tsquery('simple', query)`;
  - `company_ids`: optional list of at most 50 ids, each a company UUID or a typed id (`ISIN:...`); any other
    string answers 422 with the existing `UNRESOLVED_REFERENCE` message (`check_company_ids`). Each id is resolved
    to a canonical UUID by the rule `traverse_relations` uses for a start id (`rd_lab/semantic.py::resolve_company_id`,
    following merges), written with `arp.db.companies` directly (`company_for(session, issuer_key=<uuid>,
    issuer_scheme="INTERNAL")` for a UUID, `lookup(session, scheme, value)` for a typed id), since `arp.retrieval`
    may not import a domain, and the filter is `document_chunks.company_id IN (str(canonical UUID), ...)`; an id that resolves to no
    company (a typed id nobody has, or a well-formed UUID of no company) is listed in `unmapped_ids` and matches
    nothing. Chunks still stored under a merged-away UUID are not matched (re-indexing fixes them). Absent, null
    or `[]` searches every company;
  - `doc_types`: optional list of `DocType` values (`arp/schemas/common.py`, e.g. `10-K`, `sustainability_report`);
    an unknown value answers 422 (pydantic validation); absent, null or `[]` means all;
  - `limit`: integer 1–50, default 10.

  Response `SearchSectionsResponse`: `hits` (list) and `unmapped_ids` (list, request order). Each hit: `chunk_id`,
  `doc_id`, `company_id`, `doc_type`, `section_id`, `heading` and `heading_path` (from its section), `page`, `text`
  (the whole chunk text) and `rank` (`ts_rank_cd(tsv, query)` rounded to 6 decimals; a hit's `company_id` is the
  stored value). Only chunks whose `chunker_version` equals the current `arp.retrieval.sections.CHUNKER_VERSION`
  and whose `tsv` matches the query are hits (older chunker versions stay stored but are not searched; a document
  stored under two parser versions may answer from both, which is expected). Order: the rounded `rank` descending, then
  `chunk_id` ascending; at most `limit` hits. A query
  whose tsquery is empty (only punctuation) answers 200 with `hits: []`.
- **D2 Where it lives.** Models and the query in a new module `arp/retrieval/section_search.py` (a new file, so it
  does not touch `index.py`); route `POST /api/semantic/query/search-sections`, `operation_id="search_sections"`,
  tag `agent-semantic`, on `query_router` (viewer and up, like the other reads); a `PRIMITIVES` entry in
  `arp/agent/sandbox.py`; the capability in `platform_capabilities.py` with a `handler`, so the router offers it.
  The catalog then has 18 entries, 11 in the sandbox lane. The Explore SDK rules gain one line: what
  `search_sections` returns and that `text` is "the chunk, not the whole section". The router prompt is unchanged:
  its `documents` route stays, and its existing rule "prefer [read] whenever one does" applies, so a question a
  `search_sections` hit list answers may be routed as `read`; which route the model picks is not part of this spec.
- **D3 Two more relation kinds.** `RelationKind` gains `PARENT_OF` (rows of kind `parent_of`, edge parent → child)
  and `PPA_SUPPLIES_TO` (rows of kind `ppa_supplier_of`, edge seller → offtaker). Both: from `Company` to
  `Company`, attributes `["share_pct", "effective_date", "published_at"]`, store `company_relations`, optional
  (`available: true` like `SUPPLIES_TO`). `RdLabRelationSource.traversable` becomes
  `{FLOWS_TO, PARENT_OF, PPA_SUPPLIES_TO, SUPPLIES_TO}`. In `RelationKind` and in `_RELATIONS` both go directly
  after `SUPPLIES_TO`, in the order `PPA_SUPPLIES_TO`, `PARENT_OF`, so `relation_kinds` and the skeleton list them
  there. They are walked exactly like `SUPPLIES_TO`: start at a
  company (another start kind adds the warning `<KIND> starts at Company, not <start_kind>` and returns no edges),
  version picked by `relations_at(as_of, kind)`, outgoing edges only, hop by hop up to `depth`, each edge once per
  hop as `SUPPLIES_TO` does, capped at 500 edges with warning `edge_cap_reached:<KIND>`. Edge attributes:
  `{"share_pct": <float or null>}` (percent, 0–100, as stored). `SUPPLIES_TO` keeps `revenue_share`.
  The traverse route's docstring and the catalog entry's `summary` name the four kinds (summary: `Typed multi-hop
  relations (SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO) from companies or sectors.`); the Explore SDK rule
  "only `SUPPLIES_TO` and `FLOWS_TO` can be traversed" becomes "only `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF`
  and `FLOWS_TO` can be traversed". `ontology.compact_skeleton()`'s `Relations:` line then contains
  `Company-[SUPPLIES_TO?]->Company; Company-[PPA_SUPPLIES_TO?]->Company; Company-[PARENT_OF?]->Company;
  ValueChainSector-[FLOWS_TO?]->ValueChainSector` (one line, joined by `; `).
- **D4 No valuations, no silence audit.** No capability reads prices, market values from Yahoo or a disclosure-gap
  (silence) audit. Holdings `market_value_eur` stays as it is (portfolio data, not a STRATA price).

## Non-goals

- Writing `parent_of` or `ppa_supplier_of` rows (the company-data threads own the data fill).
- Vector or hybrid search, reranking, embeddings (`search_sections` is full text only).
- A new skill, or changing the three skills' capability lists.
- Onboarding writes (new company, ticker, theme pack) as agent capabilities.
- UI (the AgentPanel is design slice 6).

## Earlier rows this spec changes

The catalog grows from 17 to 18 entries and `traverse_relations` accepts two more kinds. The test-writer checks and
updates these earlier hidden rows in the same change: spec `agent-catalog-python-code-mode` AC-1 and AC-5 (catalog
count and order, 17 → 18; sandbox reads 10 → 11) and any row that pins the `traverse_relations` summary text;
spec `agent-semantic-layer-ontology` AC-1 (relation kind count in `GET /api/semantic/ontology`, rises by 2),
AC-66 (`/api/capabilities` sandbox ids: `search_sections` added in id order), plus any row that pins the
`compact_skeleton` `Relations:` line or the 422 traversable list; spec
`agent-turn-router` rows that list the router's read capabilities.

## Acceptance

Fixture ("fixture" in the rows below) (inserted into `document_sections` and `document_chunks`): companies A and B
registered; sections sA1 (heading "Hydrogen", heading_path ["Strategy", "Hydrogen"]), sA2 ("Wind"), sB1
("Supply"); chunks c1 (A, doc dA1, doc_type `10-K`, section sA1, page 12, text "Electrolyser capacity
reached 2 GW. Electrolyser orders rose."), c2 (A, doc dA2, `sustainability_report`, sA1, page 3, "Electrolyser
pilot started."), c3 (B, doc dB1, `10-K`, sB1, page 7, "Electrolyser supply agreement signed."), c4 (A,
dA1, `10-K`, sA2, page 20, "Offshore wind turbines installed."); c1–c4 stored with the current
`CHUNKER_VERSION`.

| ID    | Given | When | Then (observable, exact) | Checked by |
|-------|-------|------|--------------------------|------------|
| AC-1  | the app started | `GET /api/capabilities` | 18 entries; the sandbox-lane entries are 11, sorted by id, and include `search_sections` with `effect` `read`, `domain` `platform` | holdout |
| AC-2  | the app started | `GET /api/capabilities` | the `search_sections` entry's `input_schema.properties` has exactly the keys `query`, `company_ids`, `doc_types`, `limit` | holdout |
| AC-3  | fixture | `POST /api/semantic/query/search-sections` `{"query": "electrolyser"}` | 200; `hits` chunk ids in order `c1, c2, c3` (c1 ranks highest: two matches); c4 absent; `unmapped_ids` `[]` | holdout |
| AC-4  | fixture | same request as AC-3 | the c1 hit has `doc_id` `dA1`, `company_id` A, `doc_type` `10-K`, `section_id` sA1, `heading` `Hydrogen`, `heading_path` `["Strategy","Hydrogen"]`, `page` 12, `text` equal to c1's text | holdout |
| AC-5  | fixture | `{"query": "electrolyser", "company_ids": ["<A>"]}` | hits `c1, c2` only | holdout |
| AC-6  | fixture | `{"query": "electrolyser", "doc_types": ["10-K"]}` | hits `c1, c3` only | holdout |
| AC-7  | fixture | `{"query": "electrolyser", "limit": 1}` | exactly 1 hit, `c1` | holdout |
| AC-8  | fixture | `{"query": "electrolyser -pilot"}` | hits `c1, c3`; c2 absent (websearch negation) | holdout |
| AC-9  | fixture | `{"query": "\"supply agreement\""}` | hits `c3` only | holdout |
| AC-10 | fixture | `{"query": "!!!"}` | 200, `hits` `[]` | holdout |
| AC-11 | fixture | `{"query": "electrolyser", "company_ids": ["not-a-company"]}` | 422, `detail` equal to `Pass a canonical company UUID or typed ID (e.g. ISIN:...); call resolve_entities first.` | holdout |
| AC-12 | fixture | `{"query": "electrolyser", "company_ids": ["ISIN:XX0000000000"]}` (no company has it) | 200, `hits` `[]`, `unmapped_ids` `["ISIN:XX0000000000"]` | holdout |
| AC-13 | fixture | `{"query": ""}` | 422 | holdout |
| AC-14 | fixture, sandbox backend running | Explore code `RESULT = am_sdk.search_sections(query="electrolyser", company_ids=["<B>"])` | the run's `status` `done`; `result.hits` has 1 element, with `chunk_id` `c3`; the run's tool calls list exactly one call, `search_sections` | unit |
| AC-15 | fixture, model stand-in routes `{"route": "read", "capability": "search_sections", "args": {"query": "electrolyser"}, "standalone_question": "Where do filings mention electrolysers?", "reason": "search_sections answers it"}` | `POST /api/agent/turns` `{"question": "Where do filings mention electrolysers?", "context": {"workspace": "home", "company_id": "<B>"}}` | turn `status` `done`; `result.hits` has exactly 1 element, with `chunk_id` `c3` (the turn's company filled `company_ids`); `result.unmapped_ids` `[]` | holdout |
| AC-16 | the app started | `GET /api/semantic/ontology` | `relation_kinds` contains `PARENT_OF` and `PPA_SUPPLIES_TO`, each `from_kind` `Company`, `to_kind` `Company`, `attributes` `["share_pct","effective_date","published_at"]`, `store` `company_relations`, `optional` true, `available` true | holdout |
| AC-17 | rows `parent_of` P→C1 (share_pct 100, effective 2024-01-01, published 2024-03-01) and C1→C2 (share_pct 51, same dates) | `POST /api/semantic/query/traverse-relations` `{"start_ids": ["<P>"], "relations": ["PARENT_OF"], "depth": 2}` | `relations.PARENT_OF.edges` = 2 edges: hop 1 P→C1 `attributes` `{"share_pct": 100.0}`, hop 2 C1→C2 `{"share_pct": 51.0}` | holdout |
| AC-18 | rows of AC-17 | same request with `"depth": 1` | 1 edge, P→C1 | holdout |
| AC-19 | rows `ppa_supplier_of` S→O1 (share_pct null) and `parent_of` S→C1 (share_pct 100) | `{"start_ids": ["<S>"], "relations": ["PPA_SUPPLIES_TO"]}` | `relations.PPA_SUPPLIES_TO.edges` is exactly 1 edge, S→O1, `attributes` `{"share_pct": null}` | holdout |
| AC-20 | `parent_of` P→C1 share_pct 100 with effective 2024-01-01, published 2024-03-01, and a second version P→C1 share_pct 60 effective 2025-01-01, published 2025-03-01 | `PARENT_OF` from P with `"as_of": "2024-06-30"` | 1 edge with `share_pct` 100.0 | holdout |
| AC-21 | the app started | `traverse-relations` with `"relations": ["HELD_IN"]` | 422, `detail` `relation 'HELD_IN' is not traversable; traversable: FLOWS_TO, PARENT_OF, PPA_SUPPLIES_TO, SUPPLIES_TO` | holdout |
| AC-22 | the app started | `PARENT_OF` with `"start_kind": "ValueChainSector"`, `start_ids` `["x"]` | 200; `PARENT_OF.edges` `[]`; `provenance.warnings` contains `PARENT_OF starts at Company, not ValueChainSector` | holdout |
| AC-23 | none | read the Explore SDK rules text in `arp/agent/explorations.py` | it contains `search_sections` and `the chunk, not the whole section`; its `traverse_relations` line names exactly `SUPPLIES_TO`, `PPA_SUPPLIES_TO`, `PARENT_OF`, `FLOWS_TO`; the text `only \`SUPPLIES_TO\` and \`FLOWS_TO\` can be traversed` is gone | unit |
| AC-28 | fixture | `{"query": "electrolyser", "limit": 51}` | 422 | holdout |
| AC-29 | fixture | `{"query": "electrolyser", "company_ids": [<51 UUIDs>]}` | 422 | holdout |
| AC-30 | fixture | `{"query": "electrolyser", "company_ids": [], "doc_types": []}` | 200; hits `c1, c2, c3` (same as AC-3) | holdout |
| AC-31 | fixture | `{"query": "electrolyser", "company_ids": ["00000000-0000-0000-0000-000000000001"]}` (no such company) | 200, `hits` `[]`, `unmapped_ids` `["00000000-0000-0000-0000-000000000001"]` | holdout |
| AC-32 | fixture, a viewer principal | `search_sections` through the route | 200 (viewer and up may call it, like the other `agent-semantic` reads) | unit |
| AC-33 | 501 `parent_of` rows from P to 501 distinct companies | `PARENT_OF` from P, depth 1 | 500 edges; `provenance.warnings` contains `edge_cap_reached:PARENT_OF` | unit |
| AC-36 | fixture plus chunk c5 (A, dA1, `10-K`, sA1, page 12, text "Electrolyser stack replaced.") stored with `chunker_version` `old-0` | `{"query": "electrolyser"}` | hits `c1, c2, c3`; c5 absent | holdout |
| AC-38 | fixture | `{"query": "electrolyser", "doc_types": ["foo"]}` | 422 | holdout |
| AC-37 | none | `compact_skeleton()` | its `Relations:` line contains `Company-[SUPPLIES_TO?]->Company; Company-[PPA_SUPPLIES_TO?]->Company; Company-[PARENT_OF?]->Company; ValueChainSector-[FLOWS_TO?]->ValueChainSector` | unit |
| AC-34 | the app started | `GET /api/capabilities` | the `traverse_relations` entry's `summary` is `Typed multi-hop relations (SUPPLIES_TO, PPA_SUPPLIES_TO, PARENT_OF, FLOWS_TO) from companies or sectors.` | holdout |

Must not change:

| ID    | Given | When | Then (observable, exact) | Checked by |
|-------|-------|------|--------------------------|------------|
| AC-24 | `supplier_of` row X→Y share_pct 30 | `traverse-relations` `SUPPLIES_TO` from X | 1 edge X→Y, `attributes` `{"revenue_share": 0.3}` (unchanged) | holdout |
| AC-25 | `supplier_of` X→Y and `parent_of` X→Z | `SUPPLIES_TO` from X | only the X→Y edge | holdout |
| AC-26 | the app started | `GET /api/capabilities` | the plan-lane ids are exactly `document_discovery, extraction, identity_resolution, report_render, universe_build, xbrl_facts` in that order; the router lane is exactly `[query_transition_plan]` | holdout |
| AC-27 | the app started | `GET /api/agent/skills` | exactly the skills `disclosure-pipeline` (capabilities `universe_build, document_discovery, extraction, identity_resolution`), `engagement-dossier` (`query_stewardship, query_facts, query_transition_plan, resolve_entities`) and `theme-deep-dive` (`query_themes, query_theme_graph, traverse_relations, query_facts, aggregate_holdings, resolve_entities`) | holdout |
| AC-35 | the app started, no value chain configured | `traverse-relations` `{"start_kind": "ValueChainSector", "start_ids": ["x"], "relations": ["FLOWS_TO"]}` | 200; `relations.FLOWS_TO.available` false, `unavailable_reason` `value_chain_not_built` | holdout |
