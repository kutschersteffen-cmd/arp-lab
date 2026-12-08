import { lazy } from "react";

export const StewardWorkflow = lazy(() => import("../../pages/StewardWorkflow").then((x) => ({ default: x.StewardWorkflow })));
export const EngagementDashboard = lazy(() => import("../../pages/EngagementDashboard").then((x) => ({ default: x.EngagementDashboard })));
export const ReportBuilder = lazy(() => import("../../pages/ReportBuilder").then((x) => ({ default: x.ReportBuilder })));
export const PortfolioMonitor = lazy(() => import("./portfolio-monitor/PortfolioMonitor").then((x) => ({ default: x.PortfolioMonitor })));
export const RfpAnswers = lazy(() => import("../../pages/RfpAnswers").then((x) => ({ default: x.RfpAnswers })));
export const SelectionWorkbench = lazy(() => import("./SelectionWorkbench").then((x) => ({ default: x.SelectionWorkbench })));
export const TriageInbox = lazy(() => import("./triage/TriageInbox").then((x) => ({ default: x.TriageInbox })));
export const IssuerWarRoom = lazy(() => import("./IssuerWarRoom").then((x) => ({ default: x.IssuerWarRoom })));
