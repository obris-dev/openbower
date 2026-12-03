"use client";

import { useEffect, useState } from "react";
import { AnalyticsInitializer, appStart, type AnalyticsStart } from "@bower/analytics";
import { fetchAnalyticsConfig } from "@bower/api";

/** Usage analytics for the signed-in app, as its server decides
 * (GET /v1/telemetry/config): the hosted app names the person, a
 * self-hosted install sends as its anonymous stand-in, and a no (or no
 * answer) sends nothing. Asked once per page load: a sign-out is a full
 * load, so the next person asks again. */
export function AppAnalytics({ userId }: { userId: string | undefined }) {
  const [start, setStart] = useState<AnalyticsStart | null>(null);
  useEffect(() => {
    if (!userId) return;
    let cancelled = false;
    async function ask() {
      const res = await fetchAnalyticsConfig();
      if (cancelled || res.status !== "ok") return;
      setStart(appStart(res.data));
    }
    void ask();
    return () => {
      cancelled = true;
    };
  }, [userId]);
  return <AnalyticsInitializer start={start} />;
}
