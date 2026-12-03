// The app sends what its server says and nothing else: a self-hosted
// install never names a person, and a no is a no.
import { strict as assert } from "node:assert";
import { test } from "node:test";

import { appStart, marketingStart, type ServerAnalyticsConfig } from "../src/start.ts";

const hosted: ServerAnalyticsConfig = {
  enabled: true,
  key: "phc_k",
  host: "https://us.i.posthog.com",
  deployment: "hosted",
  distinct_id: "01USER",
  email: "a@acme.com",
  instance_id: null,
};
const selfHosted: ServerAnalyticsConfig = {
  ...hosted,
  deployment: "self_hosted",
  distinct_id: "9f2c0d",
  email: null,
  instance_id: "inst-1",
};

test("the hosted app names the person, with their email", () => {
  const start = appStart(hosted)!;
  assert.deepEqual(start.person, { kind: "identified", id: "01USER", email: "a@acme.com" });
  assert.deepEqual(start.properties, { surface: "app", deployment: "hosted" });
  assert.equal(start.maskText, true);
});

test("a self-hosted app is the install's anonymous stand-in, with the install's id", () => {
  // FAILS if a self-hosted browser identifies anyone, or loses the
  // install's id that ties its events to the server's.
  const start = appStart(selfHosted)!;
  assert.deepEqual(start.person, { kind: "anonymous", id: "9f2c0d" });
  assert.deepEqual(start.properties, { surface: "app", deployment: "self_hosted", instance_id: "inst-1" });
});

test("a no, a missing piece, or a deployment this bundle predates sends nothing", () => {
  assert.equal(appStart({ ...hosted, enabled: false }), null);
  assert.equal(appStart({ ...hosted, key: "" }), null);
  assert.equal(appStart({ ...hosted, distinct_id: "" }), null);
  assert.equal(appStart({ ...selfHosted, instance_id: null }), null);
  assert.equal(appStart({ ...hosted, deployment: "something_new" }), null);
});

test("the marketing site sends only with its build's key", () => {
  assert.equal(marketingStart(undefined), null);
  assert.equal(marketingStart(""), null);
  assert.deepEqual(marketingStart("phc_k")!.person, { kind: "visitor" });
});
