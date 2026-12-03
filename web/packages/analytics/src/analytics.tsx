"use client";

import { Suspense, useEffect } from "react";
import { usePathname, useSearchParams } from "next/navigation";

import { getPostHog, loadedPostHog, startAnalytics, type AnalyticsStart } from "./client";

/** Our own events, a contract with the dashboards built on them, so the
 * names live in one place. Properties are kinds, counts and flags only:
 * never a value, a prompt, a name or an email. */
export const ANALYTICS_EVENT = {
  WAITLIST_SIGNUP: "waitlist_signup",
  SHEET_CREATED: "sheet_created",
  COLUMN_ADDED: "column_added",
  FILL_STARTED: "fill_started",
} as const;
export type AnalyticsEvent = (typeof ANALYTICS_EVENT)[keyof typeof ANALYTICS_EVENT];

/** How a sheet came to be: the button the person pressed. */
export const SHEET_SOURCE = {
  CREATE_SHEET: "create_sheet",
  IMPORT_CSV: "import_csv",
} as const;

type EventProperties = Record<string, string | number | boolean>;

/** Fire and forget: analytics never holds up, or fails, what it records.
 * Nothing at all until the page started analytics. */
export function track(event: AnalyticsEvent, properties?: EventProperties): void {
  void (async () => {
    const posthog = await getPostHog();
    posthog?.capture(event, properties);
  })();
}

/** Forget the person on sign-out, so the next one on this browser starts
 * as a visitor. Synchronous: sign-out navigates away straight after. */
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

/** Starts analytics with what this page sends and records a pageview per
 * navigation. Null sends nothing: no key in the build, or the server said
 * no. Mounted once the answer is known, so the first pageview counts. */
export function AnalyticsInitializer({ start }: { start: AnalyticsStart | null }) {
  if (!start) return null;
  startAnalytics(start);
  return (
    <Suspense fallback={null}>
      <PageviewTracker />
    </Suspense>
  );
}
