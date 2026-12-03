// An event leaves the browser with attribution and nothing else from a
// URL's query: a redirect target or a token in a link never reaches
// analytics.
import { strict as assert } from "node:assert";
import { test } from "node:test";

import type { CaptureResult } from "posthog-js";

import { scrubElementsChain, scrubEvent, scrubUrl } from "../src/scrub.ts";

test("a URL keeps its attribution and loses the rest of its query and its fragment", () => {
  // FAILS if a ?next= target or a token rides an event out.
  assert.equal(
    scrubUrl("https://app.openbower.ai/login?next=%2Fsheets%2F1&token=abc&utm_source=x#frag"),
    "https://app.openbower.ai/login?utm_source=x",
  );
  assert.equal(scrubUrl("https://openbower.ai/"), "https://openbower.ai/");
  assert.equal(scrubUrl("/relative?token=abc"), "/relative");
});

test("a clicked link's href is scrubbed inside autocapture's chain", () => {
  const chain = 'a:attr__href="https://x.test/p?token=abc&ref=hn"nth-child="1"';
  assert.equal(scrubElementsChain(chain), 'a:attr__href="https://x.test/p?ref=hn"nth-child="1"');
});

test("every URL an event carries is scrubbed", () => {
  // FAILS if one of the carriers is missed: the person bags and the
  // element list ride alongside the page URL.
  const event = {
    event: "$autocapture",
    properties: {
      $current_url: "https://app.openbower.ai/?next=x",
      $referrer: "https://news.ycombinator.com/item?id=1",
      $set: { $current_url: "https://app.openbower.ai/?next=x" },
      $set_once: { $initial_current_url: "https://openbower.ai/?token=t&utm_medium=m" },
      $elements: [{ attr__href: "https://x.test/?token=abc" }],
    },
  } as unknown as CaptureResult;
  const props = scrubEvent(event)!.properties as Record<string, unknown>;
  assert.equal(props.$current_url, "https://app.openbower.ai/");
  assert.equal(props.$referrer, "https://news.ycombinator.com/item");
  assert.deepEqual(props.$set, { $current_url: "https://app.openbower.ai/" });
  assert.deepEqual(props.$set_once, { $initial_current_url: "https://openbower.ai/?utm_medium=m" });
  assert.deepEqual(props.$elements, [{ attr__href: "https://x.test/" }]);
});
