"use client";

import { answerConsent, getPostHog } from "./client";

/** A visitor's answer to the cookie banner, as PostHog keeps it. */
export const CONSENT = {
  GRANTED: "granted",
  DENIED: "denied",
  PENDING: "pending",
} as const;
export type Consent = (typeof CONSENT)[keyof typeof CONSENT];

const REOPEN_EVENT = "bower:cookie-settings";

/** The visitor's answer, or null when this page sends no analytics (no
 * key in its build), so there is nothing to ask. */
export async function consent(): Promise<Consent | null> {
  const posthog = await getPostHog();
  return posthog ? posthog.get_explicit_consent_status() : null;
}

/** Accept: PostHog may keep its cookie and identify the visit. */
export async function acceptAnalytics(): Promise<void> {
  await answerConsent(true);
}

/** Decline: PostHog keeps no identifier (the answer itself is kept in
 * the browser); visits are still counted cookieless. */
export async function declineAnalytics(): Promise<void> {
  await answerConsent(false);
}

/** Ask again: the footer's Cookie settings, so withdrawing is as easy as
 * agreeing. The banner listens for it. */
export function reopenConsent(): void {
  window.dispatchEvent(new Event(REOPEN_EVENT));
}

/** Listen for Cookie settings; returns the unsubscribe for an effect's
 * cleanup. */
export function onReopenConsent(listener: () => void): () => void {
  window.addEventListener(REOPEN_EVENT, listener);
  return () => window.removeEventListener(REOPEN_EVENT, listener);
}
