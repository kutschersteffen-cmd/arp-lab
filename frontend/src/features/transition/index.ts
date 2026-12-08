import { lazy } from "react";

export const TransitionBarrierAssessment = lazy(() => import("../../pages/TransitionBarrierAssessment").then((x) => ({ default: x.TransitionBarrierAssessment })));
export const TransitionWorkbench = lazy(() => import("../../pages/transition/TransitionWorkbench").then((x) => ({ default: x.TransitionWorkbench })));
export const PortfolioRiskMonitoringTool = lazy(() => import("../../pages/PortfolioRiskMonitoringTool").then((x) => ({ default: x.PortfolioRiskMonitoringTool })));
