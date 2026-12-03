// A page sends only when its build carries a key, and the app masks the
// text a person's own data would put on the page.
import { strict as assert } from "node:assert";
import { test } from "node:test";

import { ANALYTICS_SURFACE, analyticsStart, posthogOptions } from "../src/start.ts";

test("without a key in the build, a page sends nothing", () => {
  // FAILS if a self-hosted or source build starts analytics on its own.
  assert.equal(analyticsStart({ key: undefined, host: undefined }, ANALYTICS_SURFACE.APP), null);
  assert.equal(analyticsStart({ key: "", host: "https://r.openbower.ai" }, ANALYTICS_SURFACE.MARKETING), null);
});

test("the app masks text; the marketing site does not", () => {
  // FAILS if autocapture could read a person's cells or prompts.
  assert.equal(analyticsStart({ key: "phc_k", host: undefined }, ANALYTICS_SURFACE.APP)!.maskText, true);
  assert.equal(analyticsStart({ key: "phc_k", host: undefined }, ANALYTICS_SURFACE.MARKETING)!.maskText, false);
});

test("the host is the build's, or PostHog's US cloud when empty", () => {
  // FAILS if an empty host (a blank build arg) leaves the client hostless.
  assert.equal(analyticsStart({ key: "k", host: "" }, ANALYTICS_SURFACE.APP)!.host, "https://us.i.posthog.com");
  assert.equal(analyticsStart({ key: "k", host: "https://r.openbower.ai/" }, ANALYTICS_SURFACE.APP)!.host, "https://r.openbower.ai");
});

test("the UI host follows the host: PostHog's cloud by region, a self-hosted PostHog its own", () => {
  // FAILS if an EU or self-hosted PostHog's links point at the US cloud.
  const ui = (host: string) => analyticsStart({ key: "k", host }, ANALYTICS_SURFACE.APP)!.uiHost;
  assert.equal(ui("https://r.openbower.ai"), "https://us.posthog.com");
  assert.equal(ui("https://eu.i.posthog.com"), "https://eu.posthog.com");
  assert.equal(ui("https://posthog.acme.com"), undefined);
});

test("only the marketing site waits for consent", () => {
  // FAILS if the cookie banner's site keeps a cookie before an answer,
  // or the signed-in app starts asking.
  const marketing = posthogOptions(analyticsStart({ key: "k", host: undefined }, ANALYTICS_SURFACE.MARKETING)!);
  const app = posthogOptions(analyticsStart({ key: "k", host: undefined }, ANALYTICS_SURFACE.APP)!);
  assert.equal(marketing.cookieless_mode, "on_reject");
  assert.equal(app.cookieless_mode, undefined);
});

test("an unanswered visit on the marketing site is still counted", () => {
  // FAILS if a visitor who never answers the banner sends nothing (pending
  // under on_reject captures only when opted out by default).
  const marketing = posthogOptions(analyticsStart({ key: "k", host: undefined }, ANALYTICS_SURFACE.MARKETING)!);
  const app = posthogOptions(analyticsStart({ key: "k", host: undefined }, ANALYTICS_SURFACE.APP)!);
  assert.equal(marketing.opt_out_capturing_by_default, true);
  assert.equal(app.opt_out_capturing_by_default, undefined);
});

