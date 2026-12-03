"use client";

import type { ReactNode } from "react";
import { AnalyticsInitializer, ANALYTICS_SURFACE } from "@bower/analytics";
import { BowerThemeProvider, ToastProvider } from "@bower/ui";

export function Providers({ children }: { children: ReactNode }) {
  return (
    <BowerThemeProvider>
      <ToastProvider>{children}</ToastProvider>
      <AnalyticsInitializer surface={ANALYTICS_SURFACE.APP} maskText />
    </BowerThemeProvider>
  );
}
