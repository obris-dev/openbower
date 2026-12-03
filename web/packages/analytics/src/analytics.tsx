"use client";

import { useEffect } from "react";

import { getPostHog, startAnalytics } from "./client";
import type { AnalyticsStart } from "./start";

/** The browser's own events, a contract with the dashboards built on
 * them. A person's actions in the app are sent by the server (core's
 * telemetry), so only what has no server of ours lives here. */
export const ANALYTICS_EVENT = {
  WAITLIST_SIGNUP: "waitlist_signup",
} as const;
export type AnalyticsEvent = (typeof ANALYTICS_EVENT)[keyof typeof ANALYTICS_EVENT];

type EventProperties = Record<string, string | number | boolean>;

/** Fire and forget: analytics never holds up, or fails, what it records.
 * Nothing at all until the page started analytics. */
export function track(event: AnalyticsEvent, properties?: EventProperties): void {
  void (async () => {
    const posthog = await getPostHog();
    posthog?.capture(event, properties);
  })();
}

/** Ties this browser to a signed-in person: their id, the one the
 * server's events for them use, with their email on the person. */
export function identifyUser(user: { id: string; email: string | undefined }): void {
  void (async () => {
    const posthog = await getPostHog();
    // An empty email would overwrite the person's, as on the server.
    posthog?.identify(user.id, user.email ? { email: user.email } : undefined);
  })();
}

/** Forget the person on sign-out, so the next one on this browser starts
 * as a visitor. Awaited before sign-out navigates away: the client may
 * still be loading, and a reset skipped then would leave the person's id
 * behind. Without a key it resolves at once. */
export async function resetUser(): Promise<void> {
  const posthog = await getPostHog();
  posthog?.reset();
}

/** Mount once at the root: starts analytics, which loads the client and
 * from then on records pageviews (navigations included) and autocapture.
 * Null sends nothing. */
export function AnalyticsInitializer({ start }: { start: AnalyticsStart | null }) {
  if (start) startAnalytics(start);
  useEffect(() => {
    void getPostHog();
  }, []);
  return null;
}
