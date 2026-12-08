# The theme graph lives in Postgres tables per taxonomy version

A theme's sub-themes, activities, products, inputs and applications, and the typed edges between them, are stored in four Postgres tables (`theme_graphs`, `theme_graph_nodes`, `theme_graph_edges`, `theme_knowledge_entries`, Alembic `0008_theme_graph`). One graph belongs to one taxonomy version and is keyed by `(taxonomy_id, taxonomy_version)`; the vocabulary of node kinds and relations stays in `arp.platform.semantic.ontology`, which is the only place a relation is listed.

Three decisions go with it:

- **Not Neo4j, not the taxonomy JSON.** Postgres is v2's only store, the graph is small (hundreds of nodes per theme), and every query is "the graph of one version". Neo4j stays optional for the company graph; a theme graph in it would be a second place to keep in step. The taxonomy document in `app_documents` is immutable per version, so a graph that is proposed, reviewed and extended cannot live inside it.
- **No numbers on edges until calibrated.** An edge carries bands (`specificity`, `dependency`, `substitutability`) and sources, never a relevance score; a request with a numeric field or any other unknown field is refused. A path or exposure score would have no basis yet.
- **Company links stay outside the graph.** Which company performs, produces or operates what needs its own evidence store; the graph holds themes only, so research on a theme is done once and reused without looking at a company.

Everything a caller proposes enters as `proposed`; the API has no way to create an approved item. Only `init` approves, and only what the taxonomy already carries with a source quote.
