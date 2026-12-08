import { ScreenHead } from "../../components/ScreenHead";
import { CompanyTransition } from "./CompanyTransition";
import { EvidenceAudit } from "./EvidenceAudit";
import { PlanAnalysis } from "./PlanAnalysis";
import { PlanIndicators } from "./PlanIndicators";
import { PolicyPathways } from "./PolicyPathways";
import { Assessments } from "./Assessments";
import { SchemaStudio } from "./SchemaStudio";
import { ScorecardBuilder } from "./ScorecardBuilder";

/** The Transition Intel workbench (`#/transition/<screen>/...`, spec transition-intel-workbench §1). */
export function TransitionWorkbench({ params }: { params: string[] }) {
  const [screen = "plans", ...rest] = params;
  if (screen === "plans") return <PlanAnalysis />;
  if (screen === "company" && rest[0]) return <CompanyTransition key={rest[0]} companyRef={rest[0]} />;
  if (screen === "pathways") return <PolicyPathways key={rest.join("/")} params={rest} />;
  if (screen === "indicators") return <PlanIndicators key={rest.join("/")} params={rest} />;
  if (screen === "evidence") return <EvidenceAudit key={rest.join("/")} params={rest} />;
  if (screen === "scorecard") return <ScorecardBuilder />;
  if (screen === "assessments") return <Assessments />;
  if (screen === "schemas") return <SchemaStudio />;
  return (
    <div className="page ti-page scr-page">
      <ScreenHead crumbs={[["Not found"]]} title="Not found" />
      <div className="card ti-empty">
        <p>This Transition Intel screen does not exist.</p>
        <a href="#/transition/plans">Open Plan Analysis →</a>
      </div>
    </div>
  );
}
