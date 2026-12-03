import type { PostHogConfig } from "posthog-js";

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
  /** Keep nothing in the browser until the visitor accepts (the marketing
   * site's cookie banner); until then, and after a decline, PostHog counts
   * the visit without a cookie. The app's signed-in users are under its
   * terms. */
  askConsent: boolean;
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
    askConsent: surface === ANALYTICS_SURFACE.MARKETING,
  };
}

/** PostHog's options for this page: one module the node lane tests
 * without loading the library. */
export function posthogOptions(from: AnalyticsStart): Partial<PostHogConfig> {
  return {
    api_host: from.host,
    ...(from.uiHost ? { ui_host: from.uiHost } : {}),
    // Visitors count in trends and paths without a stored person; a
    // person exists once the app identifies one.
    person_profiles: "identified_only",
    // The first load and every App Router navigation (a history
    // change), counted by the library: the client loads once per page,
    // so a Strict Mode double effect counts nothing twice.
    capture_pageview: "history_change",
    capture_pageleave: true,
    // Asking: an unanswered visit is treated as a decline, so it is
    // counted without a cookie (on_reject alone sends nothing while
    // pending); the explicit answer the banner reads stays pending.
    ...(from.askConsent ? { cookieless_mode: "on_reject" as const, opt_out_capturing_by_default: true } : {}),
    // Recordings, heatmaps and the like follow the project's settings
    // in PostHog; the app's text is masked in all of them.
    mask_all_text: from.maskText,
    mask_all_element_attributes: from.maskText,
  };
}
