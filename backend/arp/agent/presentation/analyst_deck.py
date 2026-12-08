"""The deck step of an analyst run (spec analyst-agent-lab, slice F): a Present report seeded from the run's package.

`arp.analyst` may not import `arp.agent`, so the run reaches this through the `analyst_deck_builder` hook (`wire()`).
The report stops at its storyline for a person to approve, like every Present deck."""
from __future__ import annotations

from arp.agent.presentation.gather import PresentationIn, PresentationSource, gather
from arp.agent.presentation.sources import Source
from arp.analyst.deck import with_open_points
from arp.analyst.models import AnalystPackage
from arp.config import Settings, get_settings
from arp.core.auth import Principal
from arp.llm.factory import build_llm_client
from arp.platform.llm.base import LLMClient
from arp.reporting.service import ReportingService
from arp.schemas.reporting import PresentationOrigin
from arp.storage.factories import get_reporting_store
from arp.storage.reporting_store import ReportingStore

_READER = Principal(user_id="analyst", name="analyst", role="analyst")


async def build_analyst_deck(package: AnalystPackage, *, llm: LLMClient | None = None, store: ReportingStore | None = None,
                             settings: Settings | None = None) -> AnalystPackage:
    """The package with `open_points` extended by every claim that is not `supported` and `report_id` set to the new deck."""
    settings = settings or get_settings()
    llm = llm or build_llm_client(settings)
    store = store or get_reporting_store()
    package = with_open_points(package)
    body = PresentationIn(prompt=package.brief.question, source=PresentationSource(kind="analyst_run", id=package.run_id))
    request, _ = await gather(body, Source("analyst_run", package.run_id, package=package), llm, _READER)
    origin = PresentationOrigin(created_by=_READER.user_id, source_kind="analyst_run", source_id=package.run_id)
    manifest = await ReportingService(store).create_and_plan(request, llm, presentation=origin)
    return package.model_copy(update={"report_id": manifest.report_id})
