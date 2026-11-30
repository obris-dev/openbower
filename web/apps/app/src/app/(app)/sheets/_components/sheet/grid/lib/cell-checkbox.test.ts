import assert from "node:assert/strict";
import { test } from "node:test";

import type { SheetColumn } from "@bower/api";

import { showsBox, toggled } from "./cell-checkbox.ts";

const plain: SheetColumn = { key: "done", label: "Done", type: "checkbox", kind: "plain", immutable: false };
const ai: SheetColumn = { key: "fit", label: "Fit", type: "checkbox", kind: "ai", immutable: false, node_id: "n", current_fill_id: "" };
const text: SheetColumn = { key: "name", label: "Name", type: "text", kind: "plain", immutable: false };

test("a toggle flips the stored value, and a blank cell checks", () => {
  assert.equal(toggled("true"), "false");
  assert.equal(toggled("false"), "true");
  assert.equal(toggled(""), "true");
});

test("a person's checkbox shows its box even blank", () => {
  assert.equal(showsBox(plain, ""), true);
  assert.equal(showsBox(plain, "false"), true);
});

test("an agent's checkbox shows a box only once it holds an answer", () => {
  // FAILS if a blank AI cell shows a box: an unanswered cell would read as "no".
  assert.equal(showsBox(ai, ""), false);
  assert.equal(showsBox(ai, "false"), true);
});

test("an immutable checkbox shows a box only once it holds a value", () => {
  // FAILS if a blank immutable cell shows a box: a sender's omission
  // would read as "no".
  const pushed: SheetColumn = { ...plain, immutable: true };
  assert.equal(showsBox(pushed, ""), false);
  assert.equal(showsBox(pushed, "true"), true);
});

test("a value the checkbox cannot read shows as text", () => {
  // FAILS if any value shows a box: "maybe" would read as unchecked and
  // one click would overwrite it.
  assert.equal(showsBox(plain, "maybe"), false);
  assert.equal(showsBox(plain, "yes"), false);
});

test("only a checkbox column shows a box", () => {
  assert.equal(showsBox(text, "true"), false);
});
