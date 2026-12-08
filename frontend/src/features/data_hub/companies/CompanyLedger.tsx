import { useLocation, useNavigate } from "react-router-dom";
import { CompanyLedgerView } from "./CompanyLedgerView";
import { CompanyList } from "./CompanyList";
import { ledgerTab, type LedgerTab } from "./ledgerFormat";

/** `#/companies` is the list, `#/companies/<ref>?tab=<tab>` one company's ledger. */
export function CompanyLedger({ companyRef }: { companyRef?: string }) {
  const { search } = useLocation();
  const navigate = useNavigate();
  if (!companyRef) return <CompanyList />;
  const tab = ledgerTab(new URLSearchParams(search).get("tab"));
  const go = (t: LedgerTab) => navigate(`/companies/${encodeURIComponent(companyRef)}?tab=${t}`);
  return (
    <div className="page ledger-page">
      <p><a href="#/companies">← All companies</a></p>
      <CompanyLedgerView key={companyRef} companyRef={companyRef} tab={tab} onTab={go} />
    </div>
  );
}
