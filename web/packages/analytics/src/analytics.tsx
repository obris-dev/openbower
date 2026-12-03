"use client";

import { Suspense, useEffect } from "react";
import { usePathname, useSearchParams } from "next/navigation";

import { configureAnalytics, getPostHog, loadedPostHog, type AnalyticsOptions } from "./client";

/** Our own events, a contract with the dashboards built on them, so the
 * names live in one place. Properties are counts and kinds only: never a
 * value, a prompt, a name or an email. */
export const ANALYTICS_EVENT = {
  WAITLIST_SIGNUP: "waitlist_signup",
  SHEET_CREATED: "sheet_created",
  COLUMN_ADDED: "column_added",
  FILL_STARTED: "fill_started",
} as const;
export type AnalyticsEvent = (typeof ANALYTICS_EVENT)[keyof typeof ANALYTICS_EVENT];

type EventProperties = Record<string, string | number | boolean>;

/** Fire and forget: analytics never holds up, or fails, what it records. */
export function track(event: AnalyticsEvent, properties?: EventProperties): void {
  void (async () => {
    const posthog = await getPostHog();
    posthog?.capture(event, properties);
  })();
}

/** Ties this browser's events to a signed-in person: keyed by their id,
 * with their email on the person so a dashboard says who it is. */
export function identifyUser(user: { id: string; email: string }): void {
  void (async () => {
    const posthog = await getPostHog();
    posthog?.identify(user.id, { email: user.email });
  })();
}

/** Forget the person on sign-out, so the next one on this browser starts
 * anonymous. Synchronous: sign-out navigates away straight after. */
export function resetUser(): void {
  loadedPostHog()?.reset();
}

function PageviewTracker() {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  useEffect(() => {
    // window.location, not the pathname: it keeps any basePath, as
    // autocapture's own URLs do. The hooks only re-run this on navigation.
    const url = window.location.origin + window.location.pathname + window.location.search;
    async function capture() {
      const posthog = await getPostHog();
      posthog?.capture("$pageview", { $current_url: url });
    }
    void capture();
  }, [pathname, searchParams]);
  return null;
}

/** Mount once at the root: loads the client (autocapture with it) and
 * records a pageview per navigation. Nothing without a key. */
export function AnalyticsInitializer(props: AnalyticsOptions) {
  configureAnalytics(props);
  useEffect(() => {
    void getPostHog();
  }, []);
  return (
    <Suspense fallback={null}>
      <PageviewTracker />
    </Suspense>
  );
}
