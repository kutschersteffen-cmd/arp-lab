# Theme knowledge graph: data model (phase 1)

Status: Approved by the thread on 2026-12-02 after three spec-critic passes (all findings resolved); amended the same
day at the owner's request ("Nimm es auf", 19:58 Berlin) with external ids on nodes and a Turtle export, AC-57 to
AC-63, and with an OWL RL and SHACL consistency check ("Dann als konsistenzprüfer", 20:50 Berlin), slice 7,
AC-64 to AC-71; HS codes added as an industry code scheme on 2026-12-03 (owner: "Nutze HS codes", 06:47 Berlin),
AC-72. Basis: the owner's
standing rule of 2026-11-28 23:37 Berlin, re-confirmed 2026-11-29 12:40 Berlin ("threads approve specs themselves after
resolving all spec-critic findings").
Slug: `theme-knowledge-graph`
Risk: `risk:high` for slice 2 (new tables, Alembic revision); the other slices `risk:normal`.
Size: L as a feature, delivered as seven slices of size S (see `## Slices`).
Basis: the owner's draft "Semantic Activity Graph Design" (photos, 2026-12-02) and the review doc
"Thematic Intelligence System: review and R&D Lab gaps" (https://claude.ai/artifact/VszHKW2QfvKLHtQa2qKec6), sections
"Graph first", "Research once, store, reuse", "One basis for schemas and agents" and "Review of the Semantic Activity
Graph draft". Phase 1 builds the data structures only. Researching and filling content (sources, the pilot theme) is
phase 2 and gets its own spec.

## Decisions for the owner

1. **Who approves nodes and edges.** Default taken: a model or a user proposes, every approved item carries at least
   one source quote, and only a user with role `approver` approves or rejects. This is today's rule for activities
   (`ActivityDefinition.human_approved`) carried over to the graph.
2. **Pilot theme** (electrolysers or electrification). Not needed for phase 1: no row depends on it. Asked again in
   the phase 2 spec; recommendation stays electrolysers, because runs for it exist and can be compared.

## Why

A theme in v2 is a flat list of activities (`Taxonomy.theme.activities`). There are no sub-themes, products, inputs or
applications, and no relations between activities, so the schema, the extraction questions and the value-chain
position cannot be derived from the theme's structure. The owner wants every aspect of a theme that can be researched
without looking at a company researched once, stored with its source, and used as the basis for schemas and as the
semantic layer the agents read ("Damit dient es als input fuer schemas, als semantic layer fuer agents").

## What the user can do afterwards

1. Start a graph for a draft taxonomy version. It already holds the theme node and one activity node per activity of
   that version.
2. Propose sub-themes, activities, products or technologies, inputs or materials and applications, and typed edges
   between them, each with source quotes. A model can propose the same way. Nodes carry external ids (Wikidata,
   EuroVoc, ECLASS, ConceptNet, BONSAI) and industry codes including CPA.
3. Open the review queue, approve or reject each proposal with a reason, and see the reason later.
4. Record boundary cases, metric patterns per activity and reference companies next to the graph, under the same
   review rule.
5. An agent calls one read-only tool, `query_theme_graph`, by theme version, and gets the approved nodes and edges with
   their sources, each node's distance to the theme and the path that gives it.
6. `query_themes` explains a company's theme exposure as pathways: for each activity the run included, the path from
   that activity to the theme.
7. Export a graph to a JSON file and import such a file into another draft version as proposals. Phase 2 research
   writes its results in this format.
8. Export the approved graph as RDF Turtle (SKOS labels, OWL classes and properties) for RDF tools, with
   `--format turtle`; it needs the `rdf` extra.
9. Run a consistency check on the approved graph (`arp theme-graph check`): an OWL RL reasoner plus SHACL rules report
   cycles, mutual displacement, contradicting edges and unreachable nodes before the taxonomy is ratified.

Next step up (phase 2 and later, not here): the schema generator reads activity nodes instead of the flat list, the
pre-filter and extractor read node terms, R&D Lab shows the graph, and company-to-activity links (`PERFORMS`,
`PRODUCES`, `OPERATES`, `DEVELOPS`) get their own evidence store.

## What exists today (`origin/main` `1ebba56`)

- `backend/arp/platform/semantic/ontology.py`: `EntityKind` (17 kinds incl. `Taxonomy`, `BusinessActivity`),
  `RelationKind` (14 relations), `RelationSpec(kind, from_kind, to_kind, attributes, store, optional, available,
  unavailable_reason)`, `build_ontology()`, `compact_skeleton()`.
- `backend/arp/platform/semantic/query_engine.py`: `describe_ontology`, `traverse_relations`, `query_themes`
  (`ThemeExposure`). Served under `/api/semantic/query/*` by `backend/arp/api/routers/semantic.py`, viewer and up.
- `backend/arp/domains/rd_lab/semantic.py`: `RdLabThemeSource.query_themes` reads the newest completed theme run per
  taxonomy (`run.params["taxonomy_id"]`; theme runs also store `run.params["taxonomy_version"]`, which `query_themes`
  does not read today) and its `company_matches`
  (`activity_id`, `verdict`).
- `backend/arp/storage/taxonomy_store.py`: `TaxonomyStore` with immutable versions in `app_documents`;
  `ratify()` sets `status="ratified"` in place.
- `backend/arp/schemas/thematic.py`: `ActivityDefinition` (`activity_id`, `name`, `in_scope_description`,
  `sector_codes: list[SectorCode(system, code, origin)]`, `human_approved`, `source_citation`, `citations`).
- Alembic head on `main`: `0004_stewardiq_voice` (the chain is 0003 → 0006 → 0007 → 0005 → 0004; file numbers are not
  the order). Roles: `viewer`, `analyst`, `approver`; in `auth_mode="dev"` the
  loopback user is an `approver`.

## Goals

- G1. One controlled vocabulary for theme graph node kinds and relations, part of the existing ontology, not a second
  one.
- G2. Postgres storage of a graph per taxonomy version, with nodes, edges and knowledge entries, each carrying sources,
  status, proposer, reviewer and methodology version.
- G3. A review queue: everything enters as `proposed`; only an `approver` approves (with a source quote) or rejects
  (with a reason).
- G4. The graph of a ratified taxonomy version is read-only.
- G5. Agents read approved content through one read-only tool by theme version, with computed distance and path.
- G6. `EXPOSED_TO_THEME` is derived: pathways from a company's included activities to the theme.
- G7. Export and import of a graph as JSON, the input format for phase 2.
- G8. Linked-data ready: nodes carry external ids (Wikidata, EuroVoc, ECLASS, ConceptNet, BONSAI) and CPA codes, and the
  approved graph exports as RDF Turtle (SKOS labels, one OWL class per node kind, one property per relation) for RDF
  tools. Phase 2 fills these ids from Wikidata, CPA/NACE and EuroVoc.
- G9. A reasoner checks the approved graph for consistency (cycles, mutual displacement, contradicting edges,
  unreachable nodes); it reports, it never adds or changes graph content.

## Non-goals

- Researching content, a pilot theme or seed data beyond what `init` copies from the taxonomy.
- Any UI (graph view, review queue screen). API and CLI only.
- Changing the schema generator, the pre-filter or the extractor to read the graph.
- Company nodes or company relations in the graph, and a store for company-to-activity evidence.
- Numeric relevance, path relevance or any combined exposure score.
- Changing how taxonomies are created, versioned or ratified.
- Neo4j or an RDF triple store. The graph lives in Postgres only; Turtle is an export, not a second store.
- Turtle import, a SPARQL endpoint, or reasoner inferences stored or served as graph content. The reasoner of slice 7
  only checks; distance and pathways stay computed by the server (slices 4 and 5).
- Blocking ratification on a failed check (ratification is unchanged; the check is run by hand or by an agent).

## Anti-goals (must stay true)

- A1. No numeric relevance on an edge: an edge body with a `relevance` field (or any unknown field) is refused.
- A2. A relation type outside the vocabulary cannot be stored; a model cannot add one.
- A3. Nothing a caller proposes is approved on creation; the API has no way to create an item as `approved`.
- A4. Existing ontology entries, `traverse_relations` and the existing `query_themes` fields behave as before.

## Design

### Vocabulary (slice 1, `ontology.py`)

New `EntityKind` values: `Theme`, `SubTheme`, `ProductTechnology`, `InputMaterial`, `Application`. Activity nodes use
the existing `BusinessActivity`. These six are the **node kinds**; the theme node is the root of the graph of one
taxonomy version.

New `RelationKind` values and their allowed (from, to) pairs. Each pair is one `RelationSpec` entry. `family` says what
kind of claim the edge makes.

| Relation | Family | From → To | Example | In V1 |
|---|---|---|---|---|
| `HAS_SUBTHEME` | structural | Theme → SubTheme | Electrification → Electric mobility | yes |
| `INCLUDES_ACTIVITY` | structural | Theme → BusinessActivity; SubTheme → BusinessActivity | Electric mobility → EV manufacturing | yes |
| `PRODUCES` | structural | BusinessActivity → ProductTechnology; BusinessActivity → InputMaterial | Battery cell manufacturing → Battery cell | yes |
| `PROVIDES_SERVICE` | structural | BusinessActivity → ProductTechnology | Charging operation → EV charging | yes |
| `USES_TECHNOLOGY` | functional | BusinessActivity → ProductTechnology; ProductTechnology → ProductTechnology | EV manufacturing → Electric powertrain | yes |
| `INPUT_TO` | physical | InputMaterial → ProductTechnology; InputMaterial → InputMaterial | Lithium hydroxide → Battery cell | yes |
| `COMPONENT_OF` | physical | ProductTechnology → ProductTechnology (part → whole) | Power semiconductor → Inverter | yes |
| `PROCESSED_INTO` | physical | InputMaterial → InputMaterial | Lithium ore → Battery-grade lithium | yes |
| `USED_IN` | functional | ProductTechnology → Application | Inverter → Solar PV system | yes |
| `ENABLES` | functional | ProductTechnology → Application; ProductTechnology → ProductTechnology | Charging infrastructure → EV adoption | yes |
| `CONTRIBUTES_TO` | thematic | Application → Theme; Application → SubTheme | Electric vehicle → Electrification | yes |
| `DRIVES_DEMAND_FOR` | economic | Application → ProductTechnology; ProductTechnology → InputMaterial | EV → Battery cell | yes |
| `SUBSTITUTES_FOR` | negative | ProductTechnology → ProductTechnology | Heat pump → Gas boiler | yes |
| `DISPLACED_BY` | negative | BusinessActivity → BusinessActivity; ProductTechnology → ProductTechnology | ICE powertrain → Electric powertrain | yes |
| `REDUCES_NEED_FOR` | negative | Application → ProductTechnology | Demand response → Peak generation | no |
| `THREATENED_BY` | negative | BusinessActivity → Application | Gas boiler manufacturing → Heat pump adoption | no |
| `DEPENDS_ON` | economic | BusinessActivity → BusinessActivity | ICE component supply → ICE production | no |

That is 22 V1 pairs over 14 relations and 3 pairs not in V1. Corrections to the draft, decided here: `SELLS_TO` is
dropped (customers are out of V1 scope); `PROCESSED_FROM` is not a relation (write `PROCESSED_INTO` the other way);
`COMPONENT_OF` always points part → whole (the draft's section 11 uses it both ways); `CONTRIBUTES_TO` is defined here;
the draft's link types (physical, functional, economic, thematic) become the `family` column.

`build_ontology()` adds, per pair, a `RelationSpec` with `store="theme_graph_edges"`, `optional=False`,
`attributes=EDGE_ATTRIBUTES` (below), `available=True` for V1 pairs and `available=False`,
`unavailable_reason="not_in_v1"` for the other three. `RelationSpec` gains `family: str | None = None` (set for the 25
new entries, `None` for the existing 14). The five new entity kinds get `key="(taxonomy_id, version, node_id)"`,
`store="theme_graph_nodes"`, `workspaces=["R&D Lab"]`. `EXPOSED_TO_THEME` keeps its entry with
`store="derived: theme run include verdicts + theme_graph_edges"`. `compact_skeleton()` lists the new pairs like the
existing ones; not-in-V1 pairs are left out of the skeleton.

`EDGE_ATTRIBUTES = ["specificity", "dependency", "substitutability", "geography", "sources", "effective_from",
"effective_to", "methodology_version", "status", "reviewed_by"]`.

### Records (slice 2 and 3)

Ids are generated by the server: nodes `tgn_<12 hex>`, edges `tge_<12 hex>`, entries `tgk_<12 hex>`. All three share:

| Field | Type | Rule |
|---|---|---|
| `sources` | list of `{title: str, url: str \| null, doc_id: str \| null, page: int \| null, quote: str}` | may be empty on a proposal |
| `status` | `proposed` \| `approved` \| `rejected` | set by the server only |
| `proposer` | `{kind: "model" \| "user", id: str}` | from the request body |
| `proposed_at` | ISO timestamp | server |
| `reviewed_by`, `reviewed_at`, `review_reason` | str \| null | set by a review |
| `methodology_version` | str, 1 to 40 chars | required |
| `effective_from`, `effective_to` | ISO date \| null | `effective_to < effective_from` is 422 |

Node fields: `node_id`, `kind` (one of the six node kinds), `name` (1 to 200 chars), `definition` (str, default `""`),
`synonyms`, `abbreviations` (lists of str), `translations` (`{lang: name}`, lang a 2-letter code), `industry_codes`
(list of `{scheme: "ISIC"|"NACE"|"NAICS"|"SIC"|"GICS"|"CPC"|"CPA"|"HS", code: str}`), `external_ids` (list of
`{scheme: "wikidata"|"eurovoc"|"eclass"|"conceptnet"|"bonsai", id: str}`, default `[]`; a `wikidata` id must match
`^Q[1-9][0-9]*$`, any other id is a non-blank string; an unknown scheme or a bad id is 422; the same `(scheme, id)`
twice is 422 `duplicate external id`; several ids of one scheme are allowed), `activity_id` (str \| null; only on
`BusinessActivity`; when set it must be an `activity_id` of the taxonomy version). A graph has exactly one `Theme`
node, created by `init`: `POST /nodes` with `kind="Theme"` is 422 `graph has a theme node`. `activity_id` is unique
per graph among non-rejected nodes: a second one is 422 `activity node exists`.

Edge fields: `edge_id`, `relation` (a plain string, checked by the server against the vocabulary), `from_node_id`, `to_node_id`, `specificity` (`dedicated`|`specialised`|`multi_use`|
`generic`|null), `dependency` and `substitutability` (`high`|`medium`|`low`|null), `geography` (list of str, default
`[]`).

Knowledge entry fields: `entry_id`, `kind`, `node_id` (str \| null), `body`, by kind:

| `kind` | `node_id` | `body` |
|---|---|---|
| `boundary_case` | any node or null | `{statement: str, verdict: "in"\|"out", reason: str}` |
| `metric_pattern` | required, a `BusinessActivity` node | `{metric: str, unit: str, where_reported: str}` |
| `reference_company` | any node or null | `{company_uuid: str, expected: "in"\|"borderline"\|"out", reason: str}`; `company_uuid` must exist in `companies` |

All request bodies are Pydantic models with `extra="forbid"`; an unknown field is 422 with FastAPI's own validation
`detail`. Every refusal this spec names with a message returns `{"detail": "<message>"}` with exactly that message;
`<ids>` in a message are sorted and joined with `, ` (comma and space).

### Storage (slice 2)

One Alembic revision `0008_theme_graph`, `down_revision` = `main`'s single head at merge time (today
`0004_stewardiq_voice`), idempotent (`if_not_exists`). ORM in `backend/arp/db/postgres_models.py`.

- `theme_graphs` (PK `taxonomy_id, taxonomy_version`): `created_at`, `created_by`, `copied_from_version` (int \| null).
- `theme_graph_nodes` (PK `taxonomy_id, taxonomy_version, node_id`; FK to `theme_graphs`).
- `theme_graph_edges` (PK `taxonomy_id, taxonomy_version, edge_id`; FKs from and to `theme_graph_nodes`; unique
  `taxonomy_id, taxonomy_version, relation, from_node_id, to_node_id`).
- `theme_knowledge_entries` (PK `taxonomy_id, taxonomy_version, entry_id`; nullable FK `node_id`).
- `sources`, `translations`, `industry_codes`, `external_ids`, `body` are JSONB; `status` and `kind` have CHECK constraints.

Code: store and rules in `backend/arp/domains/rd_lab/theme_graph.py`, re-exported through
`backend/arp/domains/rd_lab/public.py`; API in `backend/arp/api/routers/theme_graph.py`; CLI under `arp theme-graph`.

### Write API (slices 2 and 3), base `/api/theme-graph/{taxonomy_id}/{version}`

Every call first loads the taxonomy version: unknown version is 404 `unknown taxonomy version`. Right after that, every
write on a ratified version is 409 `taxonomy <id> v<n> is ratified; its graph is read-only`, before any other check
(incl. `graph exists` and unknown ids; only schema validation of the body comes earlier). Every call except `init` on a
version without a graph is 404 `no graph`. Router auth as today (`authorize`: viewer reads, analyst
writes); review needs `approver`.

| Call | Success | Refusals |
|---|---|---|
| `POST /init` | 201 `{created_nodes: [ids], removed_nodes: [ids], copied_from_version: int \| null}` | 409 `graph exists` |
| `GET ` | 200 `{taxonomy_id, version, taxonomy_status, nodes, edges, entries}`, every status, ordered by id | 404 `no graph` |
| `POST /nodes` | 201 node, `status="proposed"` | 422 bad kind, bad `activity_id`, unknown field; 404 `no graph` |
| `POST /edges` | 201 edge, `status="proposed"` | 422 `unknown relation`, `relation <R> is not in V1`, `<R> does not allow <From> -> <To>`, `unknown node`, `self loop`; 409 `edge exists` |
| `POST /entries` | 201 entry, `status="proposed"` | 422 per the entry table |
| `GET /queue` | 200 list of `{item_type: "node"\|"edge"\|"entry", item}` with `status="proposed"`, oldest `proposed_at` first, ties by id | |
| `POST /review` `{item_id, decision: "approve"\|"reject", reason: str}` | 200 item with new status, `reviewed_by` = caller's `user_id` | 403 unless role `approver`; 404 unknown id; 422 `approve needs a source quote` (no source with a non-blank quote); 422 `reject needs a reason` (blank reason); 409 `edge needs approved nodes: <ids>`; 409 `node has approved edges: <ids>` (rejecting such a node); 409 `already <status>` |

Allowed review transitions: `proposed → approved`, `proposed → rejected`, `approved → rejected`. Nothing leaves
`rejected`. A review checks in this order and answers with the first refusal: unknown id, item status (`already
<status>`), for an approved edge the node statuses (`edge needs approved nodes`), for rejecting a node its approved
edges (`node has approved edges`), the reason for a reject (`reject needs a reason`), the source quote for an approve
(`approve needs a source quote`).

`init` on a draft version `n`:
1. If an earlier version `m < n` (the highest one) has a graph, copy all its nodes, edges and entries with their ids
   and statuses, and set `copied_from_version=m`.
2. Else create the theme node: `kind="Theme"`, `name` = taxonomy name, `definition` = `theme.description`,
   `status="approved"`, `proposer={kind:"user", id:"system"}`, `sources=[{title:"Taxonomy <id> v<n>", quote:
   theme.description}]`, `methodology_version="taxonomy"`.
3. For each activity of version `n` without a non-rejected activity node carrying its `activity_id`, create a `BusinessActivity`
   node: `name`, `definition=in_scope_description`, `industry_codes` from `sector_codes` (`system`→`scheme`), an
   `INCLUDES_ACTIVITY` edge from the theme node. When `human_approved` is true both are `approved` with
   `sources=[{title:"Taxonomy <id> v<n>", doc_id: source_citation.doc_id, page: source_citation.page, quote:
   source_citation.quote}]`; else both are `proposed` with `sources=[]`. Both get `proposer={kind:"user",
   id:"system"}` and `methodology_version="taxonomy"`.
4. Remove activity nodes whose `activity_id` is no longer in version `n`, with their edges and entries, and list them
   in `removed_nodes`.

Steps 3 and 4 run after step 1 or step 2.
`created_nodes` lists the nodes made by steps 2 and 3, not the copied ones.

### Agent read tool (slice 4)

`POST /api/semantic/query/theme-graph`, `operation_id="query_theme_graph"`, tag `agent-semantic`, viewer and up.

Request: `taxonomy_id: str`, `version: int | None` (None = the highest ratified version that has a graph),
`include_proposed: bool = False`, `as_of: date | None` (None = today).

Response: `taxonomy_id`, `version`, `taxonomy_status`, `nodes` (each node plus `distance: int | None` and
`path_to_theme: list[str]` of edge ids), `edges`, `entries`, `provenance` (the existing `ProvenanceEnvelope`).

- Without `include_proposed`, only `approved` items; with it, `approved` and `proposed`; never `rejected`.
- An edge is returned only when both its nodes are returned. An entry with a `node_id` is returned only when that node
  is returned; entries with `node_id=null` follow only the status and window rules.
- Items whose effective window does not contain `as_of` are left out (`effective_from <= as_of`, `effective_to` null
  or `>= as_of`).
- An explicit draft `version` is served with `provenance.warnings` containing `graph of draft taxonomy v<n>`.
- 404 `no ratified graph for <taxonomy_id>` when `version` is None and no ratified version has a graph; 404 `no graph`
  for an explicit version without one.

**Distance.** Over the returned edges, undirected, leaving out the `negative` family: `HAS_SUBTHEME` weighs 0, every
other edge 1. `distance` is the least total weight from the theme node, `null` when not reachable; the theme node has
0. `path_to_theme` lists the edge ids of that least-weight path, starting at the node and ending at the theme node;
among paths of equal weight, the one with fewer edges, then the one whose edge-id list compares smallest. Distance is position only; specificity stays on the edge.

`describe_ontology` lists `query_theme_graph` nowhere new: agents find it through the existing agent-semantic tool
listing.

### Derived exposure (slice 5)

`ThemeExposure` gains `pathways: list[ThemePathway]`, default `[]`, with `ThemePathway = {activity_id, node_id,
distance: int | None, path: list[str]}`, computed from approved items only (`include_proposed=false`). For each `company_matches` entry with `verdict="include"` in the run `query_themes`
already uses, when `run.params["taxonomy_version"]` is set and that version has a graph: the approved activity node
with that `activity_id`, its distance and `path_to_theme` computed as in slice 4 with `as_of` = today, ordered by
`activity_id`. An included activity without an approved node is skipped and adds the warning `activity <id> has no
approved node; no pathway`; a node with `distance=null` gives a pathway with `distance=null`, `path=[]`. A run without `taxonomy_version` adds the warning `run <run_id> has no taxonomy version; no pathways`;
a version without a graph adds `taxonomy <id> v<n> has no graph; no pathways`. All other `ThemeExposure` fields are
unchanged.

### Export and import (slice 6)

- `arp theme-graph export <taxonomy_id> <version> --out <file>` writes
  `{format: "arp-theme-graph/1", taxonomy_id, version, nodes, edges, entries}` with every status, sorted by id, and
  exits 0; exit 1 with `no graph` when there is none.
- `arp theme-graph import <taxonomy_id> <version> <file>` adds every node, edge and entry of the file to that draft
  graph (creating the `theme_graphs` row when the version has no graph yet, with no seeding) as `proposed` (status, reviewer and review fields in the file are ignored), with new server ids; edges and
  entries are re-pointed to the new node ids. It runs the same checks as the API and writes nothing if any item fails:
  exit 1 with the first error message. A file `Theme` node is imported only when the target graph has none; otherwise
  it maps onto the existing theme node and its edges are re-pointed there. An activity node whose `activity_id` already
  has a non-rejected node fails with `activity node exists`. On success it prints `imported <n> nodes, <m> edges, <k> entries` and exits 0.
  A file whose `format` is not `arp-theme-graph/1` exits 1 with `unsupported format`.
- `arp theme-graph export <taxonomy_id> <version> --format turtle --out <file>` (`--format` is `json` by default)
  writes RDF Turtle of the approved graph with `rdflib`, a new optional extra `rdf = ["rdflib>=7.3,<8", "pyshacl>=0.40,<0.41"]`
  (pyshacl brings `owlrl`) that is also part of `all`. Without it the command exits 1 with `turtle export needs the rdf extra: pip install "arp[rdf]"`; with
  no graph it exits 1 with `no graph`. Content:
  - Prefixes `arp: <urn:arp:ontology:>` and `g: <urn:arp:theme-graph:<taxonomy_id>:<version>:>`, plus `rdf`, `rdfs`,
    `owl`, `skos`. Every literal is plain (no datatype, no language tag) except the per-translation `prefLabel`s.
  - Vocabulary: each of the six node kinds is `arp:<Kind> a owl:Class`; each of the 14 V1 relations is
    `arp:<RELATION> a owl:ObjectProperty`.
  - Every `approved` node `g:<node_id>`: `a arp:<Kind>, skos:Concept`; `skos:prefLabel "<name>"` (no language tag)
    and one `skos:prefLabel "<name>"@<lang>` per translation; `skos:definition "<definition>"` when not empty;
    `skos:altLabel` per synonym and per abbreviation; `skos:notation "<scheme>:<code>"` per industry code;
    `skos:exactMatch <http://www.wikidata.org/entity/<id>>` per `wikidata` external id and
    `skos:notation "<scheme>:<id>"` per other external id; `arp:activityId "<activity_id>"` when set.
  - Every `approved` edge whose two nodes are approved: one triple `g:<from_node_id> arp:<RELATION> g:<to_node_id>`.
  - Nothing else: no proposed or rejected items, no edge attributes, sources, dates or knowledge entries (the JSON
    export stays the complete format).

### Consistency check (slice 7)

`arp theme-graph check <taxonomy_id> <version>` builds the slice 6 Turtle graph of the approved graph in memory and
validates it with `pyshacl` (`inference="owlrl"`) against an ontology and shapes file in the repo,
`backend/arp/domains/rd_lab/theme_graph_shapes.ttl`. The ontology part declares `COMPONENT_OF`, `INPUT_TO`,
`PROCESSED_INTO` and `HAS_SUBTHEME` as `owl:TransitiveProperty` and `DISPLACED_BY` as `owl:AsymmetricProperty`; the
SHACL part (SPARQL-based constraints allowed) holds the rules below. Findings come only from these four rules; OWL RL
inconsistency messages are not printed. `cycle` and `unreachable` read the stored edges of the Turtle graph (every
approved edge whose two nodes are approved, no effective-date filter); `contradiction` and `mutual` compare stored
edges only, not inferred triples. Slice 7 adds `"arp.domains.rd_lab" = ["theme_graph_shapes.ttl"]` to
`[tool.setuptools.package-data]` in `backend/pyproject.toml`. The check never writes to the graph or the database.

| Rule | Severity | Finds | Output line |
|---|---|---|---|
| `cycle` | violation | nodes that reach themselves over one or more edges of one relation of `COMPONENT_OF`, `INPUT_TO`, `PROCESSED_INTO`, `HAS_SUBTHEME` | `violation cycle <RELATION> <ids>`, one line per strongly connected set of nodes over that relation, listing all of its nodes |
| `mutual` | violation | `A DISPLACED_BY B` and `B DISPLACED_BY A` | `violation mutual DISPLACED_BY <ids>` |
| `contradiction` | violation | two nodes joined (either direction) by a negative-family edge (`SUBSTITUTES_FOR`, `DISPLACED_BY`) and by a physical or structural edge | `violation contradiction <negative relation> <other relation> <ids>` |
| `unreachable` | warning | a node with no distance under the slice 4 rule computed over the stored edges above, and with no negative-family edge, in either direction, joining it to a node that has a distance | `warning unreachable <id>` |

`<ids>` are node ids, sorted and joined with `, `. Each finding line is printed once (duplicates removed), lines sorted
by text, then a last line `checked <n> nodes, <m> edges; violations: <v>; warnings: <w>`, where `<n>` and `<m>` count
the approved nodes and edges of the Turtle graph before inference and `<v>`, `<w>` count the printed violation and
warning lines. Exit 0 when `v=0` (warnings alone keep exit 0), exit 1 when `v>0`. The command first checks that
`pyshacl` imports (else exit 1 with `consistency check needs the rdf extra: pip install "arp[rdf]"`), then loads the
graph (exit 1 with `no graph` when there is none).

## Glossary and decisions

Glossary (`GLOSSARY.md`), added by slice 1:
- **Theme graph**: the nodes, edges and knowledge entries of one taxonomy version. Draft while the taxonomy version is
  draft, read-only once it is ratified.
- **Node kind**: Theme, SubTheme, BusinessActivity, ProductTechnology, InputMaterial, Application.
- **Distance**: least total weight from a node to the theme node over the returned edges outside the negative family;
  `HAS_SUBTHEME` weighs 0, every other relation 1.
- **Specificity**: band on an edge (dedicated, specialised, multi-use, generic); kept apart from distance.
- **Pathway**: the path from an activity a run included for a company to the theme.

ADR `docs/adr/0003-theme-graph-in-postgres.md`, added by slice 2: the theme graph lives in Postgres tables per taxonomy
version, not in Neo4j and not in the taxonomy JSON document; numbers on edges are refused until calibrated; company
links stay outside the graph.

Defaults taken without asking: graph keyed by taxonomy version and copied forward by `init`; `approver` role reviews;
one source quote is enough to approve; hop count for distance with hierarchy at weight 0; draft section 10's V1 list;
no UI.

## Slices

| Slice | PR content | Rows | Risk |
|---|---|---|---|
| 1 | Vocabulary in `ontology.py`, `describe_ontology`, skeleton, glossary | AC-1 to AC-5, AC-47, AC-52 | normal |
| 2 | Migration, ORM, store, `init`, `GET`, `POST /nodes`, `POST /edges`, ADR | AC-6 to AC-15, AC-30, AC-38 to AC-40, AC-50, AC-57, AC-58, AC-61, AC-72 | high |
| 3 | Review, queue, ratified lock, entries, `init` copy-forward rows | AC-16 to AC-23, AC-37, AC-41 to AC-46 | normal |
| 4 | `query_theme_graph` with distance and path | AC-24 to AC-28, AC-48, AC-49, AC-53, AC-56 | normal |
| 5 | Pathways on `query_themes` | AC-29, AC-31, AC-32, AC-51, AC-54, AC-55 | normal |
| 6 | Export and import CLI, Turtle export, `rdf` extra | AC-33 to AC-36, AC-59, AC-60, AC-62, AC-63 | normal |
| 7 | Consistency check (`arp theme-graph check`, shapes file) | AC-64 to AC-71 | normal |

## Acceptance

Fixture **ELEC**: taxonomy `tax_elec` v1, draft, `derivation_method="manual"`, `Taxonomy.name` = `theme.name` =
`Electrification`, `theme.description="Shift of energy use to electricity."`, two activities:
- `act_ev`: `name="EV manufacturing"`, `in_scope_description="Assembly of battery electric passenger cars and vans,
  including the drivetrain integration, final assembly lines and the vehicle testing done before delivery."`,
  `out_of_scope_description="Making combustion engine vehicles."`, `human_approved=true`,
  `source_citation={doc_id:"doc_iea", page:12, quote:"EV manufacturing is the assembly of battery electric
  vehicles."}` (any valid `doc_type`), `sector_codes=[{system:"NACE", code:"29.10", origin:"source"}]`.
- `act_cell`: `name="Battery cell manufacturing"`, `in_scope_description="Making lithium-ion cells."`,
  `out_of_scope_description="Pack assembly."`, `human_approved=false`.

ELEC is written straight into `TaxonomyStore` (`app_documents`) with `taxonomy_id="tax_elec"`; later versions are made
with `POST /api/taxonomies/tax_elec/versions` and ratification is `POST /api/taxonomies/tax_elec/ratify` (existing
endpoints). Requests run as the dev user (`user_id="dev"`, role `approver`) unless a row says otherwise. Every proposal below that
does not name its fields uses `methodology_version:"sag-v1"`, `proposer:{kind:"model", id:"m1"}` and
`sources:[{title:"t", quote:"q"}]`; "approved" means proposed and then approved with reason `ok`.

Fixture **ELEC-G**: ELEC after `POST /api/theme-graph/tax_elec/1/init` (theme node `T`, activity nodes `A` for
`act_ev` and `B` for `act_cell`), then approved: SubTheme `S` (Electric mobility), `HAS_SUBTHEME` T→S,
`INCLUDES_ACTIVITY` S→A, ProductTechnology `P1` (Battery electric vehicle), `PRODUCES` A→P1, ProductTechnology `P2`
(Battery cell), `COMPONENT_OF` P2→P1, InputMaterial `M1` (Battery-grade lithium), `INPUT_TO` M1→P2, InputMaterial `M2`
(Lithium ore), `PROCESSED_INTO` M2→M1, ProductTechnology `P3` (ICE powertrain), `DISPLACED_BY` P3→P1; proposed only:
InputMaterial `M3` (Copper) and `INPUT_TO` M3→P2; ProductTechnology `P4` (Hydrogen truck) proposed and then rejected
with reason `out of scope`. That is 11 nodes and 10 edges. Then taxonomy v1 is ratified.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | fresh app | `POST /api/semantic/query/describe-ontology {}` | `ontology.entity_kinds` contains kinds `Theme`, `SubTheme`, `ProductTechnology`, `InputMaterial`, `Application`, each with `store="theme_graph_nodes"` | holdout |
| AC-2 | fresh app | same call | `ontology.relation_kinds` has exactly 25 entries with `store="theme_graph_edges"`: 22 with `available=true`, and 3 (`REDUCES_NEED_FOR`, `THREATENED_BY`, `DEPENDS_ON`) with `available=false`, `unavailable_reason="not_in_v1"` | holdout |
| AC-3 | fresh app | same call | exactly one entry has `kind="COMPONENT_OF"`, with `from_kind="ProductTechnology"`, `to_kind="ProductTechnology"`, `family="physical"`; no entry has `kind` `SELLS_TO` or `PROCESSED_FROM` | holdout |
| AC-4 | fresh app | same call | `skeleton` contains `ProductTechnology-[COMPONENT_OF]->ProductTechnology` and does not contain `DEPENDS_ON` | holdout |
| AC-5 | fresh app | same call | the 14 relation entries that existed before are unchanged except `EXPOSED_TO_THEME.store` (AC-47), e.g. `SUPPLIES_TO` with `optional=true`, `HELD_IN` with attributes `["as_of_date","weight","market_value_eur"]`; each has `family=null` | holdout |
| AC-6 | ELEC | `POST /api/theme-graph/tax_elec/1/init` | 201; `created_nodes` has 3 ids, `removed_nodes=[]`, `copied_from_version=null` | holdout |
| AC-7 | AC-6 | `GET /api/theme-graph/tax_elec/1` | exactly 3 nodes: `Theme` `Electrification` approved with one source whose quote is `Shift of energy use to electricity.`; `BusinessActivity` `EV manufacturing` (`activity_id="act_ev"`) approved, `industry_codes=[{"scheme":"NACE","code":"29.10"}]`, one source with quote `EV manufacturing is the assembly of battery electric vehicles.`; `BusinessActivity` `Battery cell manufacturing` proposed with `sources=[]`; exactly 2 edges, both `INCLUDES_ACTIVITY` from the theme node, the one to `EV manufacturing` approved and the other proposed | holdout |
| AC-8 | AC-6 | `POST .../init` again | 409, detail `graph exists` | holdout |
| AC-9 | ELEC | `POST /api/theme-graph/tax_elec/9/init` (no v9) | 404, detail `unknown taxonomy version` | holdout |
| AC-10 | AC-6 | `POST .../nodes {kind:"ProductTechnology", name:"Inverter", methodology_version:"sag-v1", proposer:{kind:"model", id:"m1"}, sources:[]}` (node `I`) | 201; `node_id` starts with `tgn_`, `status="proposed"` | holdout |
| AC-11 | AC-6 | the AC-10 body plus `"status":"approved"` | 422; `GET` still shows 3 nodes | holdout |
| AC-12 | AC-10 | `POST .../edges {relation:"COMPONENT_OF", from_node_id:A, to_node_id:I, methodology_version:"sag-v1", proposer:{kind:"model", id:"m1"}, sources:[{title:"t", quote:"q"}]}` | 422, detail `COMPONENT_OF does not allow BusinessActivity -> ProductTechnology` | holdout |
| AC-13 | AC-10 | the AC-12 body with `relation:"SELLS_TO"` | 422, detail `unknown relation` | holdout |
| AC-14 | AC-10 | the AC-12 body with `relation:"USES_TECHNOLOGY"` and `relevance:0.4` | 422; no edge stored | holdout |
| AC-15 | AC-10 | the AC-12 body with `relation:"USES_TECHNOLOGY"`, `effective_from:"2026-06-01"`, `effective_to:"2026-01-01"` | 422; no edge stored | holdout |
| AC-16 | AC-39 (edge `E` A→I proposed with a source; `I` proposed) | `POST .../review {item_id:E, decision:"approve", reason:"ok"}` | 409, detail `edge needs approved nodes: <I's id>` | holdout |
| AC-17 | AC-10 | `POST .../review {item_id:I, decision:"approve", reason:"ok"}` | 422, detail `approve needs a source quote` | holdout |
| AC-18 | AC-10 | `POST .../review {item_id:I, decision:"reject", reason:"  "}` | 422, detail `reject needs a reason` | holdout |
| AC-19 | AC-10, caller with role `analyst` | `POST .../review {item_id:I, decision:"reject", reason:"duplicate"}` | 403; `GET` shows `I` still `proposed` | holdout |
| AC-20 | AC-10, then node `I2` proposed like `I` with name `Inverter 2` and `sources:[{title:"IEA 2025", quote:"Inverters convert DC to AC."}]` | `POST .../review {item_id:I2, decision:"approve", reason:"matches IEA"}` | 200; `status="approved"`, `reviewed_by="dev"`, `review_reason="matches IEA"`; `GET .../queue` lists `I` and not `I2` | holdout |
| AC-21 | AC-10 | `GET .../queue` | exactly 3 items, in this order: the `Battery cell manufacturing` node and its `INCLUDES_ACTIVITY` edge (in either order, both `proposed_at` of init), then `I`; `item_type` is `node`, `edge`, `node` accordingly | holdout |
| AC-22 | AC-10, then taxonomy v1 ratified | `POST .../nodes` (AC-10 body), `POST .../review` (AC-18 body with reason `x`), `POST .../init` | each 409, detail `taxonomy tax_elec v1 is ratified; its graph is read-only`; `GET` still 200 | holdout |
| AC-23 | AC-6 | `POST .../entries {kind:"metric_pattern", node_id:<theme node id>, body:{metric:"capacity", unit:"GW", where_reported:"annual report"}, methodology_version:"sag-v1", proposer:{kind:"model", id:"m1"}, sources:[]}` | 422; no entry stored | holdout |
| AC-24 | ELEC-G | `POST /api/semantic/query/theme-graph {taxonomy_id:"tax_elec"}` | `version=1`, `taxonomy_status="ratified"`; nodes are exactly T, S, A, P1, P2, M1, M2, P3 | holdout |
| AC-25 | ELEC-G | same call | `distance`: T 0, S 0, A 1, P1 2, P2 3, M1 4, M2 5, P3 `null`; A's `path_to_theme` is [the `INCLUDES_ACTIVITY` T→A edge id]; M2's is the edge ids of `PROCESSED_INTO` M2→M1, `INPUT_TO` M1→P2, `COMPONENT_OF` P2→P1, `PRODUCES` A→P1, `INCLUDES_ACTIVITY` T→A, in that order | holdout |
| AC-26 | ELEC-G | same call with `include_proposed:true` | M3 present with `distance=4`; B present with `distance=1`; P4 absent | holdout |
| AC-27 | ELEC-G built with the `PROCESSED_INTO` M2→M1 edge proposed with `effective_to:"2026-01-31"` and then approved | same call with `as_of:"2026-02-01"` | no `PROCESSED_INTO` edge in `edges`; M2 present with `distance=null` | holdout |
| AC-28 | AC-6 (v1 draft, no ratified version) | `POST /api/semantic/query/theme-graph {taxonomy_id:"tax_elec"}` | 404, detail `no ratified graph for tax_elec` | holdout |
| AC-29 | ELEC-G and a completed theme run on `tax_elec` with `params.taxonomy_version=1`, company `C` matched `include` on `act_ev` and `exclude` on `act_cell` | `POST /api/semantic/query/themes {taxonomy_id:"tax_elec"}` | C's exposure has `pathways` of length 1: `activity_id="act_ev"`, `node_id`=A, `distance=1`, `path`=[the `INCLUDES_ACTIVITY` T→A edge id] | holdout |
| AC-30 | app on the PR head | `arp db upgrade` twice, then `arp db current` | both upgrades exit 0; `arp db current` output contains `0008_theme_graph`; tables `theme_graphs`, `theme_graph_nodes`, `theme_graph_edges`, `theme_knowledge_entries` exist | holdout |
| AC-31 | as AC-29, but the run has no `taxonomy_version` param | same call | C's `pathways=[]`; `provenance.warnings` contains `run <run_id> has no taxonomy version; no pathways` | holdout |
| AC-32 | as AC-29, but no graph exists for `tax_elec` v1 | same call | C's `pathways=[]`; `provenance.warnings` contains `taxonomy tax_elec v1 has no graph; no pathways` | holdout |
| AC-33 | ELEC-G | `arp theme-graph export tax_elec 1 --out g.json` | exit 0; file has `format="arp-theme-graph/1"`, 11 nodes and 10 edges with statuses as stored (P4 `rejected`, M3 `proposed`) | holdout |
| AC-34 | g.json from AC-33; taxonomy `tax_elec` v2 draft with the same activities, no graph | `arp theme-graph import tax_elec 2 g.json` | exit 0; prints `imported 11 nodes, 10 edges, 0 entries`; `GET /api/theme-graph/tax_elec/2/queue` lists 21 items; no node or edge id equals one in g.json | holdout |
| AC-35 | g.json with one edge changed to `relation:"SELLS_TO"`; taxonomy `tax_elec` v2 draft, no graph | `arp theme-graph import tax_elec 2 g.json` | exit 1; output contains `unknown relation`; `GET /api/theme-graph/tax_elec/2` is 404 `no graph` | holdout |
| AC-36 | a file with `format:"other/1"`; v2 draft | `arp theme-graph import tax_elec 2 <file>` | exit 1; output contains `unsupported format` | holdout |
| AC-37 | ELEC-G; taxonomy `tax_elec` v2 draft whose activities are `act_ev` (as in v1) and new `act_h2` (`human_approved=false`); `act_cell` removed | `POST /api/theme-graph/tax_elec/2/init` | 201; `copied_from_version=1`; `removed_nodes`=[B's id]; `created_nodes` has exactly 1 id | holdout |
| AC-38 | AC-10 | the AC-12 body with `relation:"DEPENDS_ON"`, `from_node_id:A`, `to_node_id:B` | 422, detail `relation DEPENDS_ON is not in V1` | holdout |
| AC-39 | AC-10 | the AC-12 body with `relation:"USES_TECHNOLOGY"` | 201; `edge_id` starts with `tge_`, `status="proposed"` | holdout |
| AC-40 | AC-39 | the same call again | 409, detail `edge exists` | holdout |
| AC-41 | AC-37 | `GET /api/theme-graph/tax_elec/2` | 11 nodes and 10 edges: the 10 v1 nodes other than B with their v1 ids and statuses, no edge touching B, and one new `BusinessActivity` node with `activity_id="act_h2"`, `status="proposed"`, with a `proposed` `INCLUDES_ACTIVITY` edge from T | holdout |
| AC-42 | ELEC-G before the ratify step | `POST .../review {item_id:<DISPLACED_BY edge id>, decision:"reject", reason:"weak source"}` | 200; `status="rejected"`, `review_reason="weak source"` | holdout |
| AC-43 | AC-42 | the same call again | 409, detail `already rejected` | holdout |
| AC-44 | ELEC-G before the ratify step | `POST .../review {item_id:A, decision:"reject", reason:"wrong"}` | 409, detail `node has approved edges: <ids>` with the ids of `INCLUDES_ACTIVITY` T→A, `INCLUDES_ACTIVITY` S→A and `PRODUCES` A→P1, sorted, comma-separated | holdout |
| AC-45 | AC-6 | the AC-23 body with `node_id`=A | 201; `entry_id` starts with `tgk_`, `status="proposed"` | holdout |
| AC-46 | AC-6 | `POST .../entries {kind:"reference_company", node_id:null, body:{company_uuid:"00000000-0000-0000-0000-000000000000", expected:"in", reason:"r"}, ...}` with no such company | 422; no entry stored | holdout |
| AC-47 | fresh app | `POST /api/semantic/query/describe-ontology {}` | the `EXPOSED_TO_THEME` entry has `store="derived: theme run include verdicts + theme_graph_edges"` | holdout |
| AC-48 | AC-6 | `POST /api/semantic/query/theme-graph {taxonomy_id:"tax_elec", version:1}` | 200; `taxonomy_status="draft"`; `provenance.warnings` contains `graph of draft taxonomy v1` | holdout |
| AC-49 | ELEC-G built with an extra proposed `COMPONENT_OF` P4→P1 edge added before P4 was rejected | theme-graph call with `include_proposed:true` | no edge in `edges` has P4's id as `from_node_id` | holdout |
| AC-50 | ELEC, no graph for v1 | `POST /api/theme-graph/tax_elec/1/edges` (AC-12 body with made-up node ids) | 404, detail `no graph` | holdout |
| AC-51 | as AC-29, with C's `act_ev` match `exposure_estimate:"significant"`, no indirect exposure, no supply-chain data | same call | C's `exposure_tier="significant"`, `supply_chain=null`, `io_indirect=null` (as on `main` for the same run) | holdout |
| AC-52 | fresh app, no `ARP_VALUE_CHAIN_DIR` | `POST /api/semantic/query/traverse-relations {start_kind:"ValueChainSector", start_ids:["DE:C24"], relations:["FLOWS_TO"]}` | `relations.FLOWS_TO.available=false`, `unavailable_reason="value_chain_not_built"` | holdout |
| AC-53 | as AC-27 | same call with `as_of:"2026-01-15"` | the `PROCESSED_INTO` edge present; M2 `distance=5` | holdout |
| AC-54 | ELEC-G, then v2 made and `init`ed (copies v1), run on `tax_elec` with `params.taxonomy_version=2` where C is `include` on `act_cell` | `POST /api/semantic/query/themes {taxonomy_id:"tax_elec"}` | C's `pathways=[]`; `provenance.warnings` contains `activity act_cell has no approved node; no pathway` | holdout |
| AC-55 | as AC-29, but before the ratify step the `INCLUDES_ACTIVITY` edges T→A and S→A were rejected (reason `test`) | same call | C has one pathway: `activity_id="act_ev"`, `node_id`=A, `distance=null`, `path=[]` | holdout |
| AC-56 | ELEC-G built with a `boundary_case` entry on P4 (`body:{statement:"s", verdict:"out", reason:"r"}`) proposed before P4 was rejected | theme-graph call with `include_proposed:true` | `entries=[]` | holdout |
| AC-57 | AC-6 | the AC-10 body plus `external_ids:[{scheme:"wikidata", id:"Q12345"}]` and `industry_codes:[{scheme:"CPA", code:"27.11"}]` | 201; in `GET /api/theme-graph/tax_elec/1` that node has exactly `external_ids=[{"scheme":"wikidata","id":"Q12345"}]` and `industry_codes=[{"scheme":"CPA","code":"27.11"}]` | holdout |
| AC-58 | AC-6 | the AC-10 body plus `external_ids:[{scheme:"wikidata", id:"lithium"}]`; then plus `external_ids:[{scheme:"dbpedia", id:"x"}]` | both 422; `GET` still shows 3 nodes | holdout |
| AC-61 | AC-6 | the AC-10 body plus `external_ids:[{scheme:"wikidata", id:"Q12345"}, {scheme:"wikidata", id:"Q12345"}]` | 422, detail `duplicate external id`; `GET` still shows 3 nodes | holdout |
| AC-59 | ELEC-G | `arp theme-graph export tax_elec 1 --format turtle --out g.ttl` | exit 0; `rdflib` parses `g.ttl` as Turtle; exactly 8 subjects have `rdf:type skos:Concept` (T, S, A, P1, P2, M1, M2, P3); exactly 8 triples have a predicate `urn:arp:ontology:<R>` with `<R>` one of the 14 V1 relations, among them `<urn:arp:theme-graph:tax_elec:1:<P2 id>> <urn:arp:ontology:COMPONENT_OF> <urn:arp:theme-graph:tax_elec:1:<P1 id>>`; P1 has `skos:prefLabel` plain literal `"Battery electric vehicle"`; no triple has the IRI of B, M3 or P4 as subject or object | holdout |
| AC-60 | ELEC-G built with P1 proposed with `external_ids:[{scheme:"wikidata", id:"Q12345"}, {scheme:"eurovoc", id:"4146"}]` and `industry_codes:[{scheme:"CPA", code:"29.10"}]` | same call | P1's IRI has exactly one `skos:exactMatch`, `<http://www.wikidata.org/entity/Q12345>`, and `skos:notation` plain literals `"CPA:29.10"` and `"eurovoc:4146"` | holdout |
| AC-62 | ELEC-G | the AC-59 call | exactly 6 subjects have `rdf:type owl:Class`: `urn:arp:ontology:` + `Theme`, `SubTheme`, `BusinessActivity`, `ProductTechnology`, `InputMaterial`, `Application`; exactly 14 subjects have `rdf:type owl:ObjectProperty`, the 14 V1 relations | holdout |
| AC-63 | `rdflib` not importable (its import patched to fail), ELEC-G | `arp theme-graph export tax_elec 1 --format turtle --out g.ttl` | exit 1; output contains `turtle export needs the rdf extra: pip install "arp[rdf]"`; no `g.ttl` written | unit |
| AC-64 | ELEC-G | `arp theme-graph check tax_elec 1` | exit 0; output is exactly one line, `checked 8 nodes, 8 edges; violations: 0; warnings: 0` | holdout |
| AC-65 | ELEC-G built with an extra `COMPONENT_OF` P1→P2 approved before the ratify step | `arp theme-graph check tax_elec 1` | exit 1; output has `violation cycle COMPONENT_OF <P1 and P2 ids>` and last line `checked 8 nodes, 9 edges; violations: 1; warnings: 0` | holdout |
| AC-66 | ELEC-G built with an extra `DISPLACED_BY` P1→P3 approved before the ratify step | same call | exit 1; output has `violation mutual DISPLACED_BY <P1 and P3 ids>` and last line `checked 8 nodes, 9 edges; violations: 1; warnings: 0` | holdout |
| AC-67 | ELEC-G built with an extra `SUBSTITUTES_FOR` P2→P1 approved before the ratify step | same call | exit 1; output has `violation contradiction SUBSTITUTES_FOR COMPONENT_OF <P1 and P2 ids>` and last line `checked 8 nodes, 9 edges; violations: 1; warnings: 0` | holdout |
| AC-68 | ELEC-G built with an extra InputMaterial `M4` (Copper wire), no edges, approved before the ratify step | same call | exit 0; output is exactly `warning unreachable <M4 id>` and `checked 9 nodes, 8 edges; violations: 0; warnings: 1`; P3 is not reported | holdout |
| AC-69 | ELEC, no graph for v1 | `arp theme-graph check tax_elec 1` | exit 1; output contains `no graph` | holdout |
| AC-70 | `pyshacl` not importable (its import patched to fail), ELEC with no graph for v1 | `arp theme-graph check tax_elec 1` | exit 1; output contains `consistency check needs the rdf extra: pip install "arp[rdf]"` and not `no graph` | unit |
| AC-71 | AC-65 | `arp theme-graph export tax_elec 1 --out a.json`, then `arp theme-graph check tax_elec 1`, then `arp theme-graph export tax_elec 1 --out b.json` | `a.json` and `b.json` are byte-identical | holdout |
| AC-72 | AC-6 | the AC-10 body plus `industry_codes:[{scheme:"HS", code:"7110.41"}]` | 201; in `GET /api/theme-graph/tax_elec/1` that node has exactly `industry_codes=[{"scheme":"HS","code":"7110.41"}]` | unit |

Must not change: AC-5 (existing ontology entries), AC-51 (existing `query_themes` exposure fields), AC-52
(`traverse_relations`).
