import type { CaptureResult } from "posthog-js";

// The only query keys an event may carry: attribution. Everything else
// (the app's ?next= targets, token-bearing links) is dropped before the
// event leaves the browser. The query string only: a secret in a path
// segment is out of reach, so none is ever routed through one.
const KEPT_QUERY_KEYS: readonly string[] = [
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_term",
  "utm_content",
  "gclid",
  "fbclid",
  "ref",
];

export function scrubUrl(value: string): string {
  let url: URL;
  try {
    url = new URL(value);
  } catch {
    const cut = value.search(/[?#]/);
    return cut === -1 ? value : value.slice(0, cut);
  }
  const kept = new URLSearchParams();
  url.searchParams.forEach((paramValue, paramKey) => {
    if (KEPT_QUERY_KEYS.includes(paramKey)) kept.set(paramKey, paramValue);
  });
  url.search = kept.toString();
  url.hash = "";
  return url.toString();
}

function scrubField(bag: Record<string, unknown>, key: string): void {
  const value = bag[key];
  if (typeof value === "string") bag[key] = scrubUrl(value);
}

// Autocapture serializes a clicked link's href into the chain string as
// attr__href="URL"; a URL never holds an unescaped quote.
const HREF_ATTR = /((?:attr__)?href)="([^"]*)"/g;

export function scrubElementsChain(chain: string): string {
  return chain.replace(HREF_ATTR, (_match, attr: string, url: string) => `${attr}="${scrubUrl(url)}"`);
}

const PAGE_URL_KEYS = [
  "$current_url",
  "$referrer",
  "$session_entry_url",
  "$session_entry_referrer",
  "$external_click_url",
] as const;
const PERSON_URL_KEYS = ["$current_url", "$referrer", "$initial_current_url", "$initial_referrer"] as const;

/** Every URL an event can carry, scrubbed: the page and session URLs,
 * the person property bags, and autocapture's clicked hrefs. */
export function scrubEvent(event: CaptureResult | null): CaptureResult | null {
  const props = event?.properties;
  if (!props) return event;
  for (const key of PAGE_URL_KEYS) scrubField(props, key);
  for (const bagKey of ["$set", "$set_once"] as const) {
    const bag = props[bagKey];
    if (bag && typeof bag === "object") {
      for (const key of PERSON_URL_KEYS) scrubField(bag as Record<string, unknown>, key);
    }
  }
  if (typeof props.$elements_chain === "string") {
    props.$elements_chain = scrubElementsChain(props.$elements_chain);
  }
  if (Array.isArray(props.$elements)) {
    for (const element of props.$elements) {
      if (element && typeof element === "object") {
        scrubField(element as Record<string, unknown>, "href");
        scrubField(element as Record<string, unknown>, "attr__href");
      }
    }
  }
  return event;
}
