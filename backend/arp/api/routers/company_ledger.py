from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query

from arp.api.deps import get_portfolio_store
from arp.db import company_view as view
from arp.db.company_ledger import ledger
from arp.db.company_ledger_models import CompanyList, LedgerOut, Tab
from arp.db.company_list import list_companies
from arp.db.session import transaction
from arp.transition_plan.indicators import load_indicators

router = APIRouter(prefix="/api", tags=["companies"])


@router.get("/company-list")
def get_company_list(
    q: str = Query("", max_length=200), country: str | None = None, nace: str | None = Query(None, max_length=20),
    portfolio: str | None = None, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
) -> CompanyList:
    """Companies by revenue (STRATA provider facts), largest first, with the figures the Company Ledger list shows."""
    with transaction() as s:
        return list_companies(s, q=q, country=country, nace=nace, portfolio=portfolio, limit=limit, offset=offset)


@router.get("/companies/{ref}/ledger", response_model_by_alias=True)
def get_company_ledger(ref: str, tab: Tab = "profile", store=Depends(get_portfolio_store)) -> LedgerOut:
    """The Company Ledger head and one tab of it."""
    with transaction() as s:
        company_id = view.resolve_ref(s, ref)
        if company_id is None:
            raise HTTPException(404, "Company not found")
        questions = {f"tp_{i.identifier.lower()}": i.question for i in load_indicators()}
        return ledger(s, company_id, tab, today=date.today(), store=store, questions=questions)
