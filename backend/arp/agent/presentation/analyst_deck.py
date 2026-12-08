"""The deck step of an analyst run (spec analyst-agent-lab, slice F): a Present report seeded from the run's package.

The run (slice C) calls it as its `deck` port: `register_ports(deck=build_analyst_deck)` in `wire()`. The report stops at
its storyline for a person to approve, like every Present deck. For the port to v2: the deck is built as `user_id`
(default "analyst"), not with the asking user's access rights."""
from __future__ import annotations

from arp.agent.presentation.gather import PresentationIn, PresentationSource, gather
from arp.agent.presentation.sources import Source
from arp.analyst.models import AnalystPackage
from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.llm.factory import build_llm_client
from arp.platform.llm.base import LLMClient
from arp.reporting.service import ReportingService
from arp.schemas.reporting import PresentationOrigin
from arp.storage.factories import get_reporting_store
from arp.storage.reporting_store import ReportingStore


async def build_analyst_deck(package: AnalystPackage, *, llm: LLMClient | None = None, store: ReportingStore | None = None,
                             settings: Settings | None = None, user_id: str = "analyst") -> str:
    """The id of a new Present report for the package. `llm` is the caller's (metered) client; without one the deck builds its own."""
    settings = settings or get_settings()
    llm = llm or build_llm_client(settings)
    store = store or get_reporting_store()
    body = PresentationIn(prompt=package.brief.question, source=PresentationSource(kind="analyst_run", id=package.run_id))
    request, usage = await gather(body, Source("analyst_run", package.run_id, package=package), llm,
                                  Principal(user_id=user_id, name=user_id, role="analyst"))
    origin = PresentationOrigin(created_by=user_id, source_kind="analyst_run", source_id=package.run_id)
    manifest = await ReportingService(store).create_and_plan(request, llm, presentation=origin)
    manifest.input_tokens += usage.input_tokens  # the GatherPlan call, as the Present route adds it
    manifest.output_tokens += usage.output_tokens
    store.save_manifest(manifest)
    return manifest.report_id
