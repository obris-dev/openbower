"use client";

import { reopenConsent } from "@bower/analytics";

/** Reopens the cookie choice, so withdrawing is as easy as agreeing. */
export function CookieSettingsButton({ className }: { className: string }) {
  return (
    <button type="button" onClick={reopenConsent} className={className}>
      Cookie settings
    </button>
  );
}
