import { ANALYTICS_SURFACE, analyticsStart } from "@bower/analytics";

// Off unless the build names a key (our hosted Worker's build settings,
// or your own): a checkout sends nothing. Directive-free, so the server
// Footer and the client providers read the same answer.
export const ANALYTICS = analyticsStart(
  { key: process.env.NEXT_PUBLIC_POSTHOG_KEY, host: process.env.NEXT_PUBLIC_POSTHOG_HOST },
  ANALYTICS_SURFACE.MARKETING,
);
