# Theme graph view: see a theme's graph, trace it up and downstream, preview the schema it gives

Status: Approved by the owner on 2026-12-06 12:03 UTC (decision card, spec head `300b6a62`), after two spec-critic rounds.
Slug: `theme-graph-view`
Risk: `risk:normal` for all three slices (no table, no Alembic revision, no change to what the graph stores).
Size: M as a feature, three slices of size S.
Basis: the owner's request (2026-12-06 11:47 UTC, "Beides starten", thread "Baue Graph-Ansicht für Themen in R&D Lab"):
a graph view of the theme knowledge graph in the R&D Lab that shows draft against approved edges and walks up and
downstream, and "derive schema from graph". Mockup (owner sees it before any build):
https://claude.ai/artifact/XWrjSWvdbbcwVsmP1PWhB6. Design: Schneeweiß and Marine, one top bar, Linear style, as agreed
for the whole app (see `argus-mockups-audit-fixes`).

## Decisions for the owner

1. **"Derive schema from graph".** Taken by the owner (2026-12-06 11:53 UTC, card "Preview only"): the view
   *previews* the extraction fields a graph would give, per approved activity, plus the search words the graph adds.
   It never writes to the schema register. Saving, testing and releasing a schema belongs to the Schema Workbench
   (separate thread); that thread can call the preview endpoint as its "start from graph" source.
2. **What "up" and "downstream" mean.** Default taken: downstream is toward the end use, upstream toward the inputs.
   Per relation: `INPUT_TO`, `COMPONENT_OF`, `PROCESSED_INTO`, `PRODUCES`, `PROVIDES_SERVICE`, `USED_IN`, `ENABLES`,
   `CONTRIBUTES_TO` run downstream from their `from` node to their `to` node. `USES_TECHNOLOGY` and
   `DRIVES_DEMAND_FOR` run the other way (what an activity uses, and what an application needs, is upstream of it).
   Not traced: `HAS_SUBTHEME`, `INCLUDES_ACTIVITY` (structure), `SUBSTITUTES_FOR`, `DISPLACED_BY` (negative), and the
   three relations not open in V1.
3. **Layout.** Default taken: a trace around one focus node, columns left to right from "Upstream 3" to
   "Downstream 3", drawn as plain SVG. No graph library is added. A whole-graph overview is a later slice.
4. **Review inside the view** (slice 3) uses the existing `POST /review` and its rules (approver role, a reason,
   a source quote on the item). No new rule.

## Why

The theme graph has had its API, review queue and agent tool since 2026-12-03 but no screen: nobody can see what is in
it, which edges are still proposed, or how far a material is from the theme. The sibling thread that fills the
electrolyser pilot and the classification backbone (NACE, CPA, HS) both put content into the graph; without a view
the owner cannot judge it. Agents already read the graph with a distance (`query_theme_graph`); the view shows the
same numbers to a person.

## What the user can do afterwards

1. Open a taxonomy version's graph from the Taxonomy Library (`#/taxonomy/graph/<taxonomy_id>/<version>`).
2. Search for a node, make it the focus, and see up to three steps upstream and three downstream.
3. Tell approved from proposed at a glance (solid against dashed amber), and hide proposed items.
4. Read a node's definition, codes, source quote, steps to the theme and links in a side panel.
5. See which extraction fields the approved activities would give, and the search words the graph adds (slice 2).
6. Approve or reject a proposed node or edge from the side panel, as an approver (slice 3).

## What exists today (`origin/main` `5cfa769e`)

- `GET /api/theme-graph/{taxonomy_id}/{version}` returns the whole graph (`Graph`: nodes, edges, entries, all
  statuses); `POST .../init`, `/nodes`, `/edges`, `/entries`, `GET .../queue`, `POST .../review` (`arp/api/routers/theme_graph.py`).
- `theme_graph_query.py`: `select_items(graph, include_proposed, as_of)` (approved, optionally proposed, never
  rejected, valid on a date), `theme_paths` (least weight to the theme node, undirected, negative relations left out,
  `HAS_SUBTHEME` weighs 0) and `_with_distances`. `query_graph` is what the agent tool reads.
- `build_taxonomy_schema(taxonomy)` in `arp/research/taxonomy_schema.py` makes, per activity, 4 percentage fields
  (`METRICS`) and 12 evidence fields (`EVIDENCE_KEYS`) = 16 fields, for a ratified taxonomy; the schema workbench and
  theme runs read that schema.
- The Taxonomy Library (`TaxonomyLibrary.tsx`, route `#/taxonomy/...`) has no link to a graph. `frontend/package.json`
  has no graph library (only `mermaid` and `three`).
- The graph is empty on `main` until the pilot thread imports content.

## Goals

- G1: a trace of the graph around one node, up and downstream, over the API.
- G2: a page that draws it, with draft against approved, a status filter, search and a side panel.
- G3: a read-only preview of the extraction fields and graph words per approved activity.
- G4: review actions in the side panel.
- G5: usable at 1440 px and 390 px, in both themes.

## Non-goals

- No whole-graph overview or force layout; no editing of nodes or edges beyond approve and reject.
- No schema is written to the register (owner decision 1); no Alembic revision; no new library.
- No numbers on edges, no company nodes (unchanged from `theme-knowledge-graph`).
- No display of the classification backbone's names (NACE, CPA, HS titles): the view shows the codes stored on the
  node; titles come when the backbone's API is merged.

## Anti-goals (must stay true)

- `GET /api/theme-graph/{taxonomy_id}/{version}`, `query_theme_graph` and `activity_pathways` return what they
  return today (their distances and filters are reused, not changed).
- `build_taxonomy_schema` produces the same schema for the same taxonomy (field ids, order, instructions).
- Rejected items are never shown by the trace, whatever the filter.

## Design

### Slice 1: trace endpoint and page

Code: `arp/domains/rd_lab/theme_graph_trace.py` (flow table, `trace_graph`), re-exported from `public.py`; the route
in `arp/api/routers/theme_graph.py`; models in `theme_graph_models.py`; page `frontend/src/pages/ThemeGraph.tsx`
(lazy, exported from `features/rd_lab/index.ts`), CSS in the page's own file under `src/styles/`.

**Flow table.** `FLOW: dict[str, Literal["forward", "backward"]]` holds the ten traced relations of decision 2;
`NOT_TRACED: frozenset[str]` holds the other relations. A unit test fails when a relation of the theme-graph
ontology (`OPEN_PAIRS`) is in neither, so a new relation forces a decision.

**`trace_graph(graph, focus, direction, depth, include_proposed, today)`.**

1. `graph` is first filtered with `select_items(graph, include_proposed, today)`; distances are
   `_with_distances` of that filtered graph (so "approved only" shows distances over approved edges, as agents see them).
2. A flow edge `u -> d` ("u is upstream of d") is an edge with relation forward: `u = from`, `d = to`; backward:
   `u = to`, `d = from`.
3. Upstream walk from the focus: step -1 are the `u` of flow edges whose `d` is the focus; step -2 are the `u` of
   those, and so on to `depth`. Downstream walk mirrors it with positive steps. `direction` is `up`, `down` or `both`.
4. A node reached more than once keeps the step with the smaller absolute value; on a tie the upstream (negative)
   step wins. The focus has step 0.
5. Order of work: walk both directions fully to `depth` (no cap), then settle repeated nodes (rule 4), then cap. Per step
   at most 50 nodes are returned: approved before proposed, then by casefolded name, then `node_id`. `more` maps
   `str(step)` (e.g. `"-1"`, `"2"`) to how many nodes of that step were left out; steps with none are absent.
6. `edges` are the filtered flow edges whose two nodes are both returned.

**API.** `GET /api/theme-graph/{taxonomy_id}/{version}/trace?node=<node_id>&direction=both&depth=2&include_proposed=true`.
Defaults: `direction=both`, `depth=2`, `include_proposed=true`. `depth` outside 1..3 answers 422. A focus that is not
in the filtered graph (unknown, rejected, or proposed while `include_proposed=false`) answers 404 `node not found`.
No graph for that taxonomy version answers 404 `no graph`, an unknown version 404 `unknown taxonomy version` (as `GET`
does today). Any signed-in role, viewer included, may read.
Response `TraceResponse`: `taxonomy_id`, `version`, `taxonomy_status`, `focus`, `nodes` (each a `ThemeGraphNode`
with `distance` and `path_to_theme` plus `step: int`), `edges` (`GraphEdge`), `more: dict[str, int]`.

**Page.** Route `#/taxonomy/graph/<taxonomy_id>/<version>[/<node_id>]`; no node in the URL means the theme node.
The Taxonomy Library row of a version gets a "Graph" link. Layout as in the mockup: breadcrumb, tabs
(Graph, Schema preview once slice 2 is in, Review queue count is a plain label until slice 3), toolbar (search,
Upstream / Both / Downstream, depth 1..3, "Approved + proposed" / "Approved only"), canvas, side panel.

- The side panel's kind label is the node kind in words: Theme, Sub-theme, Activity, Technology, Material, Application.
  Its Links list is every edge of the full graph that touches the node (structural and negative ones included) and
  passes the status filter.
- The page reads the whole graph once (search, the counts line, and every link of a node including structural ones)
  and the trace per focus. Clicking a node makes it the focus and updates the URL.
- Nodes are 168 px cards: kind, `Proposed ·` prefix for proposed nodes, a `d<n>` badge (steps to the theme, empty when
  `distance` is null), name. Proposed nodes and edges are dashed amber, approved solid. Edges touching the focus are
  navy and carry their relation name. An edge between two nodes of the same column is an arc on the left of the column.
- A column with more than 12 nodes shows 12 and a line `+<n> more` (n = the rest, plus `more[step]`); the API cap
  is 50 per step.
- Counts line (header, right): `<n> nodes · <m> edges · <p> proposed`, over the whole graph after the status filter;
  rejected items are never counted; `p` is proposed nodes plus proposed edges (entries not counted).
- A taxonomy version with no graph shows "No graph yet for this taxonomy version". An analyst on a draft version also
  gets a "Start the graph" button (`POST .../init`); on a ratified version, and for a viewer, there is no button.
- At 390 px the canvas becomes a stacked list of the same columns (group label, indented cards), the details open
  below it; no horizontal scroll of the page. Every node card is a `button` with a visible focus ring.

### Slice 2: schema preview

Code: `arp/research/taxonomy_schema.py` gets `activity_field_set(activity, taxonomy_id, version)` (the 16 fields of one
activity, in the order `build_taxonomy_schema` uses them) which `build_taxonomy_schema` calls, so both stay one
source (`activity_fields` itself is unchanged; the theme funnel uses it); `arp/domains/rd_lab/theme_graph_schema.py` (`preview_schema`); route
`GET /api/theme-graph/{taxonomy_id}/{version}/schema-preview`; tab "Schema preview" in the page.

`preview_schema(graph, taxonomy_id, version)` works on the approved graph (`select_items(..., include_proposed=False)`).
For every approved `BusinessActivity` node it returns `node_id`, `name`, `field_count` (always 16), `words` and the
`fields` (`field_id`, `name`, `data_type`) of `activity_field_set` built from an `ActivityDefinition` made from the node:
`activity_id` = the node's `activity_id` or else its `node_id`, name, `in_scope_description` = the node's definition,
`out_of_scope_description` = `""`, `seed_keywords` = `words`. `words` are, deduplicated case-insensitively and capped at 40: the terms of the activity
node; then of every node it reaches by one approved `PRODUCES`, `PROVIDES_SERVICE` or `USES_TECHNOLOGY` edge; then of
every node one approved `INPUT_TO`, `COMPONENT_OF` or `PROCESSED_INTO` edge upstream of those. A node's terms are its
name, synonyms, abbreviations, then translations sorted by language code. Within a group nodes are ordered by
casefolded name. `left_out` lists the proposed activities (`node_id`, `name`). Rejected activities appear nowhere.
The preview writes nothing: no schema register entry, no taxonomy change. No graph: 404 `no graph`, as `GET`. Any signed-in role may read. The page tab shows the
table of the mockup, the field list of the activity the user picks, and a "Create in Schema Workbench" button that is
disabled with the text "Available when the Schema Workbench is released" until that page exists.

### Slice 3: review in the side panel

For a proposed node or edge in the side panel (the focus node, and each link) an approver sees "Approve" and "Reject"
and a required reason box (button disabled while empty); it calls `POST .../review` and refreshes the graph and trace.
Other roles see no buttons. An API error (for example a missing source quote) is shown in the panel as returned. The
"Review queue" tab label reads `Review queue · <n>`, n = proposed nodes, edges and entries of the full graph (the
length of `GET .../queue`).

## Slices

1. Trace endpoint, flow table, page with graph, search, filters, side panel (read-only), link from the Library. Size S, `risk:normal`.
2. Schema preview endpoint, shared field-set function, tab. Size S, `risk:normal`.
3. Review actions in the side panel. Size S, `risk:normal`.

Each slice is its own PR; slice 2 and 3 start after slice 1 has merged (they edit the same page).

## Acceptance

Fixtures. Every item is created through the API: `POST .../init` on a **draft** taxonomy named `Electrolysers` with one
activity `PEM stack manufacturing` (human-approved, with a citation) makes the Theme node `Electrolysers`, the activity
node and the approved `INCLUDES_ACTIVITY` edge; every other node and edge is added with `POST .../nodes` and
`POST .../edges`, carries one source with quote `q` (except where a row says otherwise), and is then approved or
rejected by an approver (`POST .../review`; rejecting needs a reason). An edge can only be approved when both its
nodes are approved, so every edge touching a proposed node is proposed.

**G1.** Nodes, by kind: ProductTechnology `PEM electrolyser stack` (approved, synonym `PEM stack`, definition
`D-stack`, industry code `CPA` `28.29`), `Catalyst-coated membrane` (approved, abbreviation `CCM`), `Bipolar plate`
(approved), `Alkaline electrolyser stack` (approved), `Porous transport layer` (proposed); Application `Green hydrogen
production` (approved), `Grid balancing services` (proposed); BusinessActivity `Stack component supply` (proposed);
InputMaterial `Iridium` (approved, translation `de`: `Iridium`), `Platinum` (approved), `Titanium` (approved),
`PFSA ionomer` (proposed), `Ruthenium` (rejected). Edges, `from -> to` (approved unless marked): Iridium, Platinum
`INPUT_TO` Catalyst-coated membrane; PFSA ionomer `INPUT_TO` Catalyst-coated membrane (proposed); Titanium `INPUT_TO`
Bipolar plate; Titanium `INPUT_TO` Porous transport layer (proposed); Stack component supply `PRODUCES` Bipolar plate
(proposed, added without a source); Catalyst-coated membrane, Bipolar plate `COMPONENT_OF` PEM electrolyser stack;
Porous transport layer `COMPONENT_OF` PEM electrolyser stack (proposed); PEM stack manufacturing `PRODUCES` PEM
electrolyser stack; PEM electrolyser stack `USED_IN` Green hydrogen production; PEM electrolyser stack `USED_IN` Grid
balancing services (proposed); Green hydrogen production `CONTRIBUTES_TO` Electrolysers; Grid balancing services
`CONTRIBUTES_TO` Electrolysers (proposed); Alkaline electrolyser stack `SUBSTITUTES_FOR` PEM electrolyser stack;
Ruthenium `INPUT_TO` Catalyst-coated membrane (rejected). Totals: 15 nodes and 17 edges in all (with the Theme node, the
activity node and the `INCLUDES_ACTIVITY` edge), 4 proposed nodes and 6 proposed edges, 1 rejected node and 1 rejected
edge, 14 flow edges that are not rejected (15 with Ruthenium's). Distances to the theme (proposed items included): Green hydrogen production 1, Grid balancing
services 1, PEM stack manufacturing 1, PEM electrolyser stack 2, Catalyst-coated membrane 3, Porous transport layer 3,
Bipolar plate 3, Iridium 4, Platinum 4, PFSA ionomer 4, Titanium 4, Stack component supply 4.

**G2.** a draft taxonomy with its Theme node, ProductTechnology nodes `X` and `Y`, X `COMPONENT_OF` Y and Y
`COMPONENT_OF` X, all approved. **G3.** a draft taxonomy with its Theme node, ProductTechnology `F` and 55 approved
InputMaterial nodes `M01`..`M55`, each `INPUT_TO` F, all approved.
In the table, "the stack" is `PEM electrolyser stack`; the nodes listed for a step are a set (the response order is the
rule-5 order, but no row depends on it); a trace is with `direction=both&depth=2&include_proposed=true`
unless the row says otherwise.

| ID | Given | When | Then (observable, exact) | Checked by |
|----|-------|------|--------------------------|------------|
| AC-1 | G1 | `GET .../trace?node=<the stack>` (defaults) | 200; `focus` is the stack's id; 13 nodes and 14 edges; step -2: Iridium, Platinum, PFSA ionomer, Titanium, Stack component supply; step -1: Bipolar plate, Catalyst-coated membrane, PEM stack manufacturing, Porous transport layer; step 0: the stack; step +1: Grid balancing services, Green hydrogen production; step +2: Electrolysers; `more` is `{}`; the stack's `distance` is 2 | holdout |
| AC-2 | G1 | trace of the stack with `depth=1` | 7 nodes, 6 edges; steps -1 and +1 as in AC-1; no node at step -2 or +2 | holdout |
| AC-3 | G1 | trace of the stack with `direction=up&depth=3&include_proposed=false` | 7 nodes, 6 edges; step -2: Iridium, Platinum, Titanium; step -1: Bipolar plate, Catalyst-coated membrane, PEM stack manufacturing; step 0 the stack; no node has a positive step; no node or edge has status `proposed` | holdout |
| AC-4 | G1 | trace of the stack with `direction=down&depth=3` | 4 nodes, 4 edges; step +1: Grid balancing services, Green hydrogen production; step +2: Electrolysers; no node at a negative step and none at +3 | holdout |
| AC-5 | G1 | `trace?node=<Electrolysers>&direction=up&depth=3` | 8 nodes, 8 edges; step -1: Grid balancing services, Green hydrogen production; step -2: the stack; step -3: Bipolar plate, Catalyst-coated membrane, PEM stack manufacturing, Porous transport layer; `PEM stack manufacturing` is at step -3 although it is linked to the theme by `INCLUDES_ACTIVITY` | holdout |
| AC-6 | G1 | trace of the stack with `depth=3` | `Alkaline electrolyser stack` and `Ruthenium` are not in `nodes`; no edge in `edges` has relation `SUBSTITUTES_FOR` | holdout |
| AC-7 | G1 | trace with `node=<Ruthenium>`; with `node=<Stack component supply>&include_proposed=false`; with `node=nope` | each answers 404 with detail `node not found` | holdout |
| AC-8 | G1 | trace of the stack with `depth=0`; with `depth=4` | each answers 422 | holdout |
| AC-9 | G1 | trace of the stack with `include_proposed=false` | `Catalyst-coated membrane` has `distance` 3, `Electrolysers` 0, the stack 2; each returned node's `distance` equals the one `POST /api/semantic/query/theme-graph` returns for the same node with `{taxonomy_id, version, include_proposed: false}` | holdout |
| AC-10 | a draft taxonomy version with no graph; an unknown taxonomy id | trace of any node; trace on the unknown id | 404 with detail `no graph`; 404 with detail `unknown taxonomy version` | holdout |
| AC-11 | G2 | trace from X, `depth=2`, both | exactly 2 nodes (X at step 0, Y at step -1: a tie goes upstream) and 2 edges | holdout |
| AC-12 | G3 | trace from F, `depth=1`, both | step -1 has exactly 50 nodes, `M01`..`M50`; `more` is `{"-1": 5}`; `edges` has 50 entries | holdout |
| AC-13 | the theme-graph ontology (`OPEN_PAIRS`) | a unit test lists its relations | each is in exactly one of `FLOW` and `NOT_TRACED`; `FLOW` holds the 10 relations of decision 2 with the directions given there | unit |
| AC-14 | G1, signed in as `viewer` | trace of the stack | 200 | holdout |
| AC-15 | G1 | `GET .../theme-graph/<id>/<version>` | the response lists 15 nodes and 17 edges (all statuses) | holdout |
| AC-15b | G1 | `POST /api/semantic/query/theme-graph` with `{taxonomy_id, version, include_proposed: false}` | exactly 10 nodes; distances: Electrolysers 0, Green hydrogen production 1, PEM stack manufacturing 1, the stack 2, Catalyst-coated membrane 3, Bipolar plate 3, Iridium 4, Platinum 4, Titanium 4, Alkaline electrolyser stack `null` | holdout |
| AC-15c | G1 | a unit test calls `activity_pathways` | the pathway of `PEM stack manufacturing`'s `activity_id` has distance 1 | unit |
| AC-16 | G1 loaded, slice 1 build | open `#/taxonomy/graph/<id>/<version>` | the focus node (navy border) is `Electrolysers`; its column heading is `Focus`; `Green hydrogen production` and `Grid balancing services` are under `Upstream 1`; the stack is under `Upstream 2` | evaluator |
| AC-17 | AC-16 page | read the counts line | exactly `14 nodes · 16 edges · 10 proposed` | evaluator |
| AC-18 | AC-16 page | look at `Grid balancing services` and `Green hydrogen production` | the first has a dashed amber border and the text `Proposed ·` before its kind; the second has a solid border and no such text | evaluator |
| AC-19 | AC-16 page | type `PEM` in search and pick `PEM electrolyser stack` | the URL ends with that node's id and the stack's card has the navy 2 px focus border | evaluator |
| AC-20 | AC-19 page | read the columns | they show the AC-1 trace; each edge touching the stack is navy and labelled with its relation name | evaluator |
| AC-21 | AC-19 page | read the side panel | kind `Technology`, status `Approved`, definition `D-stack`, codes `CPA 28.29`, source quote `q`, steps to the theme `2`, and 7 links: Catalyst-coated membrane, Bipolar plate, Porous transport layer (Proposed), PEM stack manufacturing, Alkaline electrolyser stack, Green hydrogen production, Grid balancing services (Proposed) | evaluator |
| AC-22 | AC-19 page | choose "Approved only" | no dashed node or edge is left; the counts line reads `10 nodes · 10 edges · 0 proposed` | evaluator |
| AC-23 | AC-22 page | choose "Approved + proposed" | the dashed items are back and the counts line reads `14 nodes · 16 edges · 10 proposed` | evaluator |
| AC-24 | AC-19 page | click `Catalyst-coated membrane` | that card gets the navy 2 px border and the URL ends with its node id | evaluator |
| AC-25 | AC-24 page | press the browser's back button | the stack is the focus again and the URL ends with its node id | evaluator |
| AC-26 | a draft taxonomy version with no graph, an analyst | open its graph URL, press "Start the graph" | before: the text `No graph yet for this taxonomy version`; after: the Theme node is shown as the focus | evaluator |
| AC-27 | a viewer on a draft version with no graph; anyone on a ratified version with no graph | open its graph URL | the text `No graph yet for this taxonomy version` and no "Start the graph" button | evaluator |
| AC-28 | AC-19 page at 390 px | scroll the page | it does not scroll horizontally (document width equals viewport width) | evaluator |
| AC-29 | AC-19 page at 390 px | read the columns | a list with group labels `Upstream 2`, `Upstream 1`, `Focus`, `Downstream 1`, `Downstream 2`; each node card is at least 44 px high | evaluator |
| AC-30 | AC-19 page | press Tab repeatedly | focus reaches every node card, the search box and each toolbar control; each shows a visible focus ring | evaluator |
| AC-31 | AC-19 page with `data-theme="light"` and with `"dark"` | measure body text and the grey labels against their backgrounds | contrast is at least 4.5:1 in both themes | evaluator |
| AC-32 | AC-16 page | open the Taxonomy Library | the row of the G1 version has a "Graph" link that opens the AC-16 URL | evaluator |
| AC-33 | G1 | `GET .../schema-preview` | 200; `activities` has exactly one entry, for `PEM stack manufacturing`, with `field_count` 16, 16 `fields` and `words` exactly `["PEM stack manufacturing", "PEM electrolyser stack", "PEM stack", "Bipolar plate", "Catalyst-coated membrane", "CCM"]` | holdout |
| AC-34 | G1 | `GET .../schema-preview` | `left_out` has exactly one entry, whose `name` is `Stack component supply` and whose `node_id` is that node's id | holdout |
| AC-35 | G1 | `GET .../schema-preview`, then list the schema registry and read the taxonomy | the registry and the taxonomy are the same as before the call | holdout |
| AC-36 | a ratified taxonomy `T` with activities `a1`, `a2`, `a3` | `build_taxonomy_schema(T)` | field ids in order: for each activity `<tid>_<aid>_revenue_pct`, `_capex_pct`, `_opex_pct`, `_rd_pct`, then `_revenue_amount`, `_capex_amount`, `_rd_amount`, `_rd_programme`, `_milestone`, `_capacity`, `_backlog`, `_partnerships`, `_news_momentum`, `_stage_ideation`, `_stage_innovation`, `_stage_commercial`; then the KPI ids; 48 activity fields in all; each `extraction_instructions` equal to the text pinned in the test | holdout |
| AC-37 | G1, signed in as `viewer`; a version with no graph | `GET .../schema-preview` | 200; 404 with detail `no graph` | holdout |
| AC-38 | AC-19 page, slice 2 | open tab "Schema preview" | a table row `PEM stack manufacturing` with `16` fields and `6` words (the length of `words` in AC-33) | evaluator |
| AC-39 | AC-38 page | read above the table | a banner names the left-out proposed activity `Stack component supply` | evaluator |
| AC-40 | AC-38 page | pick the row | the side list shows its 16 fields and the 6 words `PEM stack manufacturing`, `PEM electrolyser stack`, `PEM stack`, `Bipolar plate`, `Catalyst-coated membrane`, `CCM` | evaluator |
| AC-41 | AC-38 page | look at "Create in Schema Workbench" | the button is disabled and its explanation reads `Available when the Schema Workbench is released` | evaluator |
| AC-42 | AC-19 page, slice 3, an approver, focus `Porous transport layer` | leave the reason box empty | "Approve" and "Reject" are disabled | evaluator |
| AC-43 | AC-42 page on a freshly built G1 | type the reason `checked`, press "Approve" | the card turns solid; the status reads `Approved`; the counts line drops from 10 to 9 proposed; the tab reads `Review queue · 9` | evaluator |
| AC-44 | AC-19 page, slice 3, an analyst, focus `Porous transport layer` | read the side panel | there is no "Approve" or "Reject" button | evaluator |
| AC-45 | AC-19 page on a freshly built G1 (no earlier review), slice 3, an approver, focus `Stack component supply` | open its link `PRODUCES Bipolar plate`, reason `x`, press "Reject" | the edge and the `Bipolar plate` card leave the canvas (only `Stack component supply` remains); the counts line reads `14 nodes · 15 edges · 9 proposed` | evaluator |
| AC-46 | a freshly built G1, slice 3, an approver, focus `Grid balancing services` | on its link `CONTRIBUTES_TO Electrolysers` give reason `ok` and press "Approve" | the panel shows `edge needs approved nodes: ` followed by the node id of `Grid balancing services`; the counts line is unchanged | evaluator |
| AC-47 | a freshly built G1 (no earlier review), slice 3 build | read the tab labels | `Review queue · 10` | evaluator |

Must not change: AC-15, AC-15b, AC-15c, AC-36 (and the existing theme-graph holdout rows, which stay `keep`).
