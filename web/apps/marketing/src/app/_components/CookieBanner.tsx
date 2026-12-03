"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { acceptAnalytics, consent, CONSENT, declineAnalytics, onReopenConsent } from "@bower/analytics";
import { Button } from "@bower/ui";

/** The cookie choice, centred along the foot of the page: shown until a
 * visitor answers, and again from the footer's Cookie settings. Accept all
 * and Essential only weigh the same, and the page stays usable behind it.
 * Essential cookies (sign-in, settings) need no consent; analytics keeps
 * nothing in the browser until Accept all. Renders nothing where this
 * build sends no analytics. */
// Why the choice is on screen: asked unprompted on a first visit, or
// reopened from Cookie settings, where a keyboard user is far from it.
const OPENED = {
  FIRST_VISIT: "first_visit",
  SETTINGS: "settings",
} as const;
type Opened = (typeof OPENED)[keyof typeof OPENED];

export function CookieBanner() {
  const [opened, setOpened] = useState<Opened | null>(null);
  const open = opened !== null;
  // Where focus was when Cookie settings reopened the choice, so it goes
  // back there once the visitor answers.
  const opener = useRef<HTMLElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    async function ask() {
      const answer = await consent();
      if (!cancelled && answer === CONSENT.PENDING) setOpened(OPENED.FIRST_VISIT);
    }
    void ask();
    const stop = onReopenConsent(() => {
      opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      setOpened(OPENED.SETTINGS);
    });
    return () => {
      cancelled = true;
      stop();
    };
  }, []);

  if (!open) return null;

  async function choose(choice: () => Promise<void>) {
    await choice();
    setOpened(null);
    opener.current?.focus();
    opener.current = null;
  }

  return (
    <section
      aria-labelledby="cookie-choice-title"
      className="fixed inset-x-4 bottom-4 z-50 mx-auto flex max-w-2xl flex-col gap-4 rounded-xl bg-surface p-5 shadow-xl ring-1 ring-hairline sm:bottom-6 sm:flex-row sm:items-center sm:gap-6 sm:p-6"
    >
      <div className="min-w-0 flex-1">
        {/* A label, not a heading: the banner comes first in the document, so
            a heading here would open the outline ahead of the page's h1. */}
        <p id="cookie-choice-title" className="text-base font-semibold text-foreground">
          We use cookies
        </p>
        <p className="mt-1 text-sm text-muted">
          By clicking &ldquo;Accept all&rdquo;, you agree to cookies for functional and analytics purposes.{" "}
          <Link href="/privacy" className="text-foreground underline underline-offset-2">
            Privacy policy
          </Link>
        </p>
      </div>
      <div className="flex shrink-0 gap-2">
        {/* Focus moves in only when Cookie settings asked: an unprompted ask
            never takes focus from the page. */}
        <Button
          variant="secondary"
          autoFocus={opened === OPENED.SETTINGS}
          onClick={() => void choose(acceptAnalytics)}
          className="flex-1 sm:flex-none"
        >
          Accept all
        </Button>
        <Button variant="secondary" onClick={() => void choose(declineAnalytics)} className="flex-1 sm:flex-none">
          Essential only
        </Button>
      </div>
    </section>
  );
}
