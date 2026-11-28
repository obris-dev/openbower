import assert from "node:assert/strict";
import { test } from "node:test";

import type { SheetColumn } from "@bower/api";

import { clearable } from "./cell-clear.ts";

const plain: SheetColumn = { key: "name", label: "Name", type: "text", kind: "plain", immutable: false };
const ai: SheetColumn = { key: "a", label: "A", type: "text", kind: "ai", immutable: false, node_id: "n", current_fill_id: "" };
const webhook: SheetColumn = { key: "w", label: "W", type: "text", kind: "webhook", immutable: false, node_id: "n" };
const base: SheetColumn = { key: "company", label: "Company", type: "text", kind: "plain", immutable: true };

test("a cell holding a value can be cleared", () => {
  assert.equal(clearable(plain, { data: { name: "Acme" }, states: {} }), true);
  assert.equal(clearable(ai, { data: { a: "Widgets" }, states: {} }), true);
});

test("an empty cell has nothing to clear", () => {
  assert.equal(clearable(plain, { data: {}, states: {} }), false);
  assert.equal(clearable(ai, { data: { a: "" }, states: {} }), false);
});

test("an AI cell with a record and no value can be cleared", () => {
  assert.equal(clearable(ai, { data: {}, states: { a: { state: "no_evidence", tools: {} } } }), true);
});

test("a cell being filled cannot be cleared, value or not", () => {
  // FAILS if the pending check goes: the fill lands into the cleared cell.
  assert.equal(clearable(ai, { data: { a: "Widgets" }, states: { a: { state: "pending", tools: {} } } }), false);
  assert.equal(clearable(ai, { data: {}, states: { a: { state: "pending", tools: {} } } }), false);
});

test("a column no person writes is never cleared", () => {
  assert.equal(clearable(webhook, { data: {}, states: { w: { state: "sent", tools: {} } } }), false);
  assert.equal(clearable(base, { data: { company: "acme.com" }, states: {} }), false);
});
