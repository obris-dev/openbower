export { AnalyticsInitializer, ANALYTICS_EVENT, identifyUser, resetUser, track, type AnalyticsEvent } from "./analytics";
export { ANALYTICS_SURFACE, type AnalyticsSurface } from "./client";

/** The class that keeps an element (and what it holds) out of
 * autocapture: put it on anything showing a person's own data. */
export const NO_CAPTURE_CLASS = "ph-no-capture";
