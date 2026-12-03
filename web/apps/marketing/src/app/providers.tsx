"use client";

import type { ReactNode } from "react";
import { AnalyticsInitializer } from "@bower/analytics";
import { BowerThemeProvider } from "@bower/ui";

import { CookieBanner } from "./_components/CookieBanner";
import { ANALYTICS } from "./_lib/analytics";

export function Providers({ children }: { children: ReactNode }) {
  return (
    <BowerThemeProvider>
      {/* First in the document: a keyboard or screen reader meets the cookie
          choice before the page (it is fixed, so it still sits at the foot). */}
      {ANALYTICS?.askConsent ? <CookieBanner /> : null}
      {children}
      <AnalyticsInitializer start={ANALYTICS} />
    </BowerThemeProvider>
  );
}
