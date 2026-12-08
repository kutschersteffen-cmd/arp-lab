"""Public facade for the Data Hub bounded context."""

from __future__ import annotations

from arp.domains.data_hub.backbone import CodeView, DuplicateCode, MissingFile, import_backbone
from arp.domains.data_hub.backbone import lookup as lookup_backbone_code
from arp.domains.data_hub.semantic.facts import PostgresFactSource
from arp.domains.data_hub.semantic.holdings import PortfolioHoldingsSource
from arp.domains.data_hub.semantic.metric_source import PostgresMetricSource
from arp.domains.data_hub.semantic.operations import DataHubOperationsSource
from arp.domains.data_hub.semantic.resolver import PostgresEntityResolver, legacy_keys, stw_company_uuid
from arp.holdings import security_master
from arp.publish.facts import PublishStore
from arp.publish.reader import facts_as_of
from arp.storage.identifier_map import IdentifierMapStore
from arp.storage.issuer_sectors import IssuerSectorStore
from arp.storage.portfolio_store import PortfolioStore
from arp.storage.portfolio_store_factory import build_portfolio_store

DOMAIN_NAME = "data_hub"

__all__ = [
    "DOMAIN_NAME",
    "CodeView",
    "DuplicateCode",
    "DataHubOperationsSource",
    "IdentifierMapStore",
    "IssuerSectorStore",
    "MissingFile",
    "PortfolioHoldingsSource",
    "PortfolioStore",
    "PostgresEntityResolver",
    "PostgresFactSource",
    "PostgresMetricSource",
    "PublishStore",
    "build_portfolio_store",
    "facts_as_of",
    "import_backbone",
    "legacy_keys",
    "lookup_backbone_code",
    "security_master",
    "stw_company_uuid",
]
