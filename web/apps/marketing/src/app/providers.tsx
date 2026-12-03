"use client";

import type { ReactNode } from "react";
import { AnalyticsInitializer, marketingStart } from "@bower/analytics";
import { BowerThemeProvider } from "@bower/ui";

// Only our hosted build's .env.production carries the key, so a
// self-hosted marketing site sends nothing.
const ANALYTICS = marketingStart(process.env.NEXT_PUBLIC_POSTHOG_KEY);

export function Providers({ children }: { children: ReactNode }) {
  return (
    <BowerThemeProvider>
      {children}
      <AnalyticsInitializer start={ANALYTICS} />
    </BowerThemeProvider>
  );
}
