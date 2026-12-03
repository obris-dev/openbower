"use client";

import type { PostHog } from "posthog-js";

import { posthogOptions, type AnalyticsStart } from "./start";

let start: AnalyticsStart | null = null;
let instance: PostHog | null = null;
let loading: Promise<PostHog | null> | null = null;

/** Name what this page sends. The first start wins: one page, one build. */
export function startAnalytics(next: AnalyticsStart): void {
  start ??= next;
}

/** The client, loaded on first use so it stays out of the first bundle;
 * null (and never loaded) until something started it. */
export async function getPostHog(): Promise<PostHog | null> {
  if (instance) return instance;
  if (!start) return null;
  loading ??= load(start);
  return loading;
}

/** Record the visitor's answer. Changing it resets the library between
 * cookieless and stored capture, which drops every registered property,
 * so the surface is registered again after it. */
export async function answerConsent(granted: boolean): Promise<void> {
  const posthog = await getPostHog();
  if (!posthog || !start) return;
  if (granted) posthog.opt_in_capturing();
  else posthog.opt_out_capturing();
  posthog.register({ surface: start.surface });
}

async function load(from: AnalyticsStart): Promise<PostHog | null> {
  try {
    const { default: posthog } = await import("posthog-js");
    posthog.init(from.key, posthogOptions(from));
    posthog.register({ surface: from.surface });
    instance = posthog;
    return posthog;
  } catch (error) {
    console.error("Failed to load PostHog:", error);
    loading = null;
    return null;
  }
}
