import { lazy } from "react";

export const ArgusFlow = lazy(() => import("../../pages/ArgusFlow").then((x) => ({ default: x.ArgusFlow })));
export const ArgusReview = lazy(() => import("../../pages/ArgusReview").then((x) => ({ default: x.ArgusReview })));
export { ArgusNew, openNewFlow } from "../../pages/ArgusStart";
export { ArgusOverview } from "../../pages/ArgusOverview";
export const ArgusWalkthrough = lazy(() => import("../../pages/ArgusWalkthrough").then((x) => ({ default: x.ArgusWalkthrough })));
export const DeskStart = lazy(() => import("../../pages/desk/DeskStart").then((x) => ({ default: x.DeskStart })));
export const DeskChat = lazy(() => import("../../pages/desk/DeskChat").then((x) => ({ default: x.DeskChat })));
export const ArgusLedger = lazy(() => import("../../pages/ArgusLedger").then((x) => ({ default: x.ArgusLedger })));
export const ArgusSettings = lazy(() => import("../../pages/ArgusSettings").then((x) => ({ default: x.ArgusSettings })));
export const RatingsRoute = lazy(() => import("../../pages/Ratings").then((x) => ({ default: x.RatingsRoute })));
export const ArgusMonitor = lazy(() => import("../../pages/ArgusMonitor").then((x) => ({ default: x.ArgusMonitor })));
export const ArgusInspector = lazy(() => import("../../pages/ArgusInspector").then((x) => ({ default: x.ArgusInspector })));
