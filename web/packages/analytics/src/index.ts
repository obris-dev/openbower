export {
  AnalyticsInitializer,
  ANALYTICS_EVENT,
  resetUser,
  SHEET_SOURCE,
  track,
  type AnalyticsEvent,
} from "./analytics";
export { type AnalyticsPerson, type AnalyticsStart } from "./client";
export { appStart, marketingStart, type ServerAnalyticsConfig } from "./start";

/** The class that keeps an element (and what it holds) out of
 * autocapture: put it on anything showing a person's own data. */
export const NO_CAPTURE_CLASS = "ph-no-capture";
