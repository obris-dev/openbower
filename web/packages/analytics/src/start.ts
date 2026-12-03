import type { AnalyticsStart } from "./client";

const DEPLOYMENT = { HOSTED: "hosted", SELF_HOSTED: "self_hosted" } as const;
const SURFACE = { MARKETING: "marketing", APP: "app" } as const;
const POSTHOG_HOST = "https://us.i.posthog.com";

/** The server's answer (GET /v1/telemetry/config), as the app reads it. */
export type ServerAnalyticsConfig = {
  enabled: boolean;
  key: string;
  host: string;
  deployment: string;
  distinct_id: string;
  email: string | null;
  instance_id: string | null;
};

/** What the app sends, from its server's answer alone. Nothing when the
 * server says no, names no one, or names a deployment this bundle
 * predates (the answer that promises least). Hosted names the person;
 * self-hosted is the install's anonymous stand-in for them, with the
 * install's id on every event. */
export function appStart(config: ServerAnalyticsConfig): AnalyticsStart | null {
  if (!config.enabled || !config.key || !config.distinct_id) return null;
  const host = config.host || POSTHOG_HOST;
  if (config.deployment === DEPLOYMENT.HOSTED) {
    return {
      key: config.key,
      host,
      properties: { surface: SURFACE.APP, deployment: DEPLOYMENT.HOSTED },
      maskText: true,
      person: { kind: "identified", id: config.distinct_id, email: config.email },
    };
  }
  if (config.deployment === DEPLOYMENT.SELF_HOSTED && config.instance_id) {
    return {
      key: config.key,
      host,
      properties: { surface: SURFACE.APP, deployment: DEPLOYMENT.SELF_HOSTED, instance_id: config.instance_id },
      maskText: true,
      person: { kind: "anonymous", id: config.distinct_id },
    };
  }
  return null;
}

/** The marketing site: its build's key (only our hosted build has one),
 * a visitor by the browser's own id. Nothing without a key. */
export function marketingStart(key: string | undefined): AnalyticsStart | null {
  if (!key) return null;
  return {
    key,
    host: POSTHOG_HOST,
    properties: { surface: SURFACE.MARKETING },
    maskText: false,
    person: { kind: "visitor" },
  };
}
