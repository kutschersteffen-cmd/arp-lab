"""Public facade for the R&D Lab bounded context."""

from __future__ import annotations

from arp.domains.rd_lab.bom import import_boms, list_boms, parse_file, review_line, show_bom
from arp.domains.rd_lab.bom_models import Bom, BomLine
from arp.domains.rd_lab.semantic import RdLabRelationSource, RdLabThemeSource
from arp.domains.rd_lab.theme_catalog import (
    MERGED as CATALOG_MERGED,
)
from arp.domains.rd_lab.theme_catalog import (
    STATUSES as CATALOG_STATUSES,
)
from arp.domains.rd_lab.theme_catalog import (
    CatalogError,
    import_rows,
    list_lines,
    listed,
    load_records,
    merge_candidates,
    parse_csv,
    radar_rows,
    sector_gaps,
    seed_rows,
    suggest_merges,
    taxonomy_rows,
    track_candidate,
    untrack_candidate,
)
from arp.domains.rd_lab.theme_catalog import (
    Row as CatalogRow,
)
from arp.domains.rd_lab.theme_catalog import (
    normalise as catalog_normalise,
)
from arp.domains.rd_lab.theme_catalog_draft import (
    DRAFT_METHODS as CATALOG_DRAFT_METHODS,
)
from arp.domains.rd_lab.theme_catalog_draft import (
    make_drafter,
    run_draft,
)
from arp.domains.rd_lab.theme_graph import (
    ThemeGraphError,
    add_edge,
    add_node,
    init_graph,
    load_taxonomy,
    read_graph,
)
from arp.domains.rd_lab.theme_graph_check import check_graph
from arp.domains.rd_lab.theme_graph_io import export_json, import_json
from arp.domains.rd_lab.theme_graph_models import (
    EdgeIn,
    EntryIn,
    Graph,
    GraphEdge,
    GraphEntry,
    GraphNode,
    InitResult,
    NodeIn,
    QueryThemeGraphResponse,
    QueueItem,
    ReviewIn,
    SchemaPreview,
    Status,
    TraceResponse,
)
from arp.domains.rd_lab.theme_graph_review import add_entry, review_item, review_queue
from arp.domains.rd_lab.theme_graph_schema import preview_schema
from arp.domains.rd_lab.theme_graph_trace import Direction, trace_graph
from arp.domains.rd_lab.theme_graph_turtle import export_turtle
from arp.domains.rd_lab.theme_tracking import (
    TrackingError,
    load_documents,
    run_line,
    track_after_scan,
    track_week,
    tracking_lines,
)
from arp.domains.rd_lab.theme_tracking import (
    query_terms as tracked_query_terms,
)
from arp.emerging_themes.pipeline import run_emerging_themes
from arp.research.pipeline import create_theme_run, execute_theme_run, load_theme_run_matches
from arp.storage.taxonomy_store import TaxonomyStore
from arp.storage.topic_store import TopicStateStore

DOMAIN_NAME = "rd_lab"

__all__ = [
    "Bom",
    "BomLine",
    "CATALOG_DRAFT_METHODS",
    "CATALOG_MERGED",
    "CATALOG_STATUSES",
    "DOMAIN_NAME",
    "CatalogError",
    "CatalogRow",
    "Direction",
    "EdgeIn",
    "EntryIn",
    "Graph",
    "GraphEdge",
    "GraphEntry",
    "GraphNode",
    "InitResult",
    "NodeIn",
    "QueryThemeGraphResponse",
    "QueueItem",
    "RdLabRelationSource",
    "RdLabThemeSource",
    "ReviewIn",
    "SchemaPreview",
    "Status",
    "TaxonomyStore",
    "ThemeGraphError",
    "TopicStateStore",
    "TraceResponse",
    "TrackingError",
    "add_edge",
    "add_entry",
    "add_node",
    "catalog_normalise",
    "check_graph",
    "create_theme_run",
    "execute_theme_run",
    "export_json",
    "export_turtle",
    "import_boms",
    "import_json",
    "import_rows",
    "init_graph",
    "list_boms",
    "list_lines",
    "listed",
    "load_theme_run_matches",
    "load_documents",
    "load_records",
    "make_drafter",
    "load_taxonomy",
    "merge_candidates",
    "parse_csv",
    "parse_file",
    "preview_schema",
    "radar_rows",
    "read_graph",
    "review_item",
    "review_line",
    "review_queue",
    "run_line",
    "run_draft",
    "run_emerging_themes",
    "sector_gaps",
    "seed_rows",
    "show_bom",
    "suggest_merges",
    "taxonomy_rows",
    "trace_graph",
    "track_after_scan",
    "track_candidate",
    "track_week",
    "tracked_query_terms",
    "tracking_lines",
    "untrack_candidate",
]
