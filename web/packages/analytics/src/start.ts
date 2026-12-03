/** Which page an event came from, on every event. */
export const ANALYTICS_SURFACE = {
  MARKETING: "marketing",
  APP: "app",
} as const;
export type AnalyticsSurface = (typeof ANALYTICS_SURFACE)[keyof typeof ANALYTICS_SURFACE];

export const POSTHOG_HOST = "https://us.i.posthog.com";

// Where "view in PostHog" and the toolbar point, for the hosts that are
// PostHog's own cloud (or our relay in front of it). A self-hosted
// PostHog serves its UI from its own host, the library's default.
const CLOUD_UI_HOSTS: Record<string, string> = {
  "https://us.i.posthog.com": "https://us.posthog.com",
  "https://eu.i.posthog.com": "https://eu.posthog.com",
  "https://r.openbower.ai": "https://us.posthog.com",
};

export type AnalyticsStart = {
  key: string;
  host: string;
  uiHost: string | undefined;
  surface: AnalyticsSurface;
  /** Captured text and attributes, masked where the page shows a
   * person's own data (the app). */
  maskText: boolean;
};

/** What this page sends, from its build's two values: nothing without a
 * key. The repo carries none; our hosted Workers set the key and our
 * relay in their build settings, and anyone can set their own to record
 * into their own PostHog. An empty host means PostHog's US cloud. */
export function analyticsStart(
  build: { key: string | undefined; host: string | undefined },
  surface: AnalyticsSurface,
): AnalyticsStart | null {
  if (!build.key) return null;
  const host = (build.host || POSTHOG_HOST).replace(/\/+$/, "");
  return {
    key: build.key,
    host,
    uiHost: CLOUD_UI_HOSTS[host],
    surface,
    maskText: surface === ANALYTICS_SURFACE.APP,
  };
}
