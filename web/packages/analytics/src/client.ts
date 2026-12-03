"use client";

import type { PostHog } from "posthog-js";

import { scrubEvent } from "./scrub";

/** Which surface an event came from, on every event: the marketing site
 * and the app share one project and are told apart by this. */
export const ANALYTICS_SURFACE = {
  MARKETING: "marketing",
  APP: "app",
} as const;
export type AnalyticsSurface = (typeof ANALYTICS_SURFACE)[keyof typeof ANALYTICS_SURFACE];

export type AnalyticsOptions = {
  surface: AnalyticsSurface;
  // Autocapture records a clicked element's text. The app's text is the
  // person's own data (cells, prompts, sheet names), so it is masked
  // there; the marketing site's text is ours.
  maskText: boolean;
};

let instance: PostHog | null = null;
let loading: Promise<PostHog | null> | null = null;
let options: AnalyticsOptions | null = null;

/** Name the surface before the first load. The first caller wins: one
 * app, one surface. */
export function configureAnalytics(next: AnalyticsOptions): void {
  options ??= next;
}

/** The client, loaded on first use so it stays out of the first bundle.
 * Null (and never loaded) without NEXT_PUBLIC_POSTHOG_KEY: development,
 * previews and every self-hosted build send nothing. */
export async function getPostHog(): Promise<PostHog | null> {
  if (instance) return instance;
  loading ??= load();
  return loading;
}

/** The client if it already loaded, without loading it. */
export function loadedPostHog(): PostHog | null {
  return instance;
}

async function load(): Promise<PostHog | null> {
  const key = process.env.NEXT_PUBLIC_POSTHOG_KEY;
  if (!key || !options) return null;
  const surface = options.surface;
  const maskText = options.maskText;
  try {
    const { default: posthog } = await import("posthog-js");
    posthog.init(key, {
      api_host: process.env.NEXT_PUBLIC_POSTHOG_HOST ?? "https://us.i.posthog.com",
      ui_host: "https://us.posthog.com",
      // Anonymous visitors still count in trends and paths; a stored
      // person exists only once the app identifies one.
      person_profiles: "identified_only",
      // Pageviews are captured by AnalyticsInitializer so client-side
      // navigations count, not only the first load.
      capture_pageview: false,
      capture_pageleave: true,
      // Usage counts only: no recordings, no surveys (each would load
      // its own script on every page).
      disable_session_recording: true,
      disable_surveys: true,
      mask_all_text: maskText,
      mask_all_element_attributes: maskText,
      before_send: scrubEvent,
    });
    posthog.register({ surface });
    instance = posthog;
    return posthog;
  } catch (error) {
    console.error("Failed to load PostHog:", error);
    loading = null;
    return null;
  }
}
