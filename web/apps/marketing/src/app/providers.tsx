"use client";

import type { ReactNode } from "react";
import { AnalyticsInitializer, ANALYTICS_SURFACE } from "@bower/analytics";
import { BowerThemeProvider } from "@bower/ui";

export function Providers({ children }: { children: ReactNode }) {
  return (
    <BowerThemeProvider>
      {children}
      <AnalyticsInitializer surface={ANALYTICS_SURFACE.MARKETING} maskText={false} />
    </BowerThemeProvider>
  );
}
