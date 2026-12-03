"use client";

import type { ReactNode } from "react";
import { AnalyticsInitializer, ANALYTICS_SURFACE, analyticsStart } from "@bower/analytics";
import { BowerThemeProvider, ToastProvider } from "@bower/ui";

// Off unless the build names a key (our hosted Worker's build settings,
// or your own): a checkout sends nothing.
const ANALYTICS = analyticsStart(
  { key: process.env.NEXT_PUBLIC_POSTHOG_KEY, host: process.env.NEXT_PUBLIC_POSTHOG_HOST },
  ANALYTICS_SURFACE.APP,
);

export function Providers({ children }: { children: ReactNode }) {
  return (
    <BowerThemeProvider>
      <ToastProvider>{children}</ToastProvider>
      <AnalyticsInitializer start={ANALYTICS} />
    </BowerThemeProvider>
  );
}
