"use client";

import type { PostHog, PostHogConfig } from "posthog-js";

import { scrubEvent } from "./scrub";

/** Who the events are from. A visitor is the browser's own random id (the
 * marketing site); an identified person is a hosted user, by id with
 * their email; an anonymous person is a self-hosted install's stand-in
 * for a user, which the browser keeps nowhere (memory only), so the id
 * is always the one its server handed it. */
export type AnalyticsPerson =
  | { kind: "visitor" }
  | { kind: "identified"; id: string; email: string | null }
  | { kind: "anonymous"; id: string };

export type AnalyticsStart = {
  key: string;
  host: string;
  /** On every event: the surface, the deployment, an install's id. */
  properties: Record<string, string>;
  /** Autocapture's text and attributes, masked where the page shows a
   * person's own data (the app). */
  maskText: boolean;
  person: AnalyticsPerson;
};

let start: AnalyticsStart | null = null;
let instance: PostHog | null = null;
let loading: Promise<PostHog | null> | null = null;

/** Name what this page sends. The first start wins: one page, one
 * answer (a sign-out is a full load, which starts over). */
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

/** The client if it already loaded, without loading it. */
export function loadedPostHog(): PostHog | null {
  return instance;
}

function initOptions(from: AnalyticsStart): Partial<PostHogConfig> {
  const base: Partial<PostHogConfig> = {
    api_host: from.host,
    ui_host: "https://us.posthog.com",
    // Pageviews are captured by AnalyticsInitializer so client-side
    // navigations count, not only the first load.
    capture_pageview: false,
    capture_pageleave: true,
    // Usage counts only: no recordings, no surveys (each would load its
    // own script on every page).
    disable_session_recording: true,
    disable_surveys: true,
    mask_all_text: from.maskText,
    mask_all_element_attributes: from.maskText,
    before_send: scrubEvent,
  };
  if (from.person.kind === "anonymous") {
    // No cookie, no storage, no person profile: the stand-in lives in
    // this page alone and is the server's to hand out.
    return {
      ...base,
      persistence: "memory",
      person_profiles: "never",
      bootstrap: { distinctID: from.person.id },
    };
  }
  // Visitors count in trends and paths without a stored person; a
  // person exists once the app identifies one.
  return { ...base, person_profiles: "identified_only" };
}

async function load(from: AnalyticsStart): Promise<PostHog | null> {
  try {
    const { default: posthog } = await import("posthog-js");
    posthog.init(from.key, initOptions(from));
    posthog.register(from.properties);
    const person = from.person;
    if (person.kind === "identified") {
      posthog.identify(person.id, person.email ? { email: person.email } : undefined);
    }
    instance = posthog;
    return posthog;
  } catch (error) {
    console.error("Failed to load PostHog:", error);
    loading = null;
    return null;
  }
}
