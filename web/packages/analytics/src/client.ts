"use client";

import type { PostHog } from "posthog-js";

import type { AnalyticsStart } from "./start";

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

async function load(from: AnalyticsStart): Promise<PostHog | null> {
  try {
    const { default: posthog } = await import("posthog-js");
    posthog.init(from.key, {
      api_host: from.host,
      ...(from.uiHost ? { ui_host: from.uiHost } : {}),
      // Visitors count in trends and paths without a stored person; a
      // person exists once the app identifies one.
      person_profiles: "identified_only",
      // The first load and every App Router navigation (a history
      // change), counted by the library: the client loads once per page,
      // so a Strict Mode double effect counts nothing twice.
      capture_pageview: "history_change",
      capture_pageleave: true,
      // Recordings, heatmaps and the like follow the project's settings
      // in PostHog; the app's text is masked in all of them.
      mask_all_text: from.maskText,
      mask_all_element_attributes: from.maskText,
    });
    posthog.register({ surface: from.surface });
    instance = posthog;
    return posthog;
  } catch (error) {
    console.error("Failed to load PostHog:", error);
    loading = null;
    return null;
  }
}
