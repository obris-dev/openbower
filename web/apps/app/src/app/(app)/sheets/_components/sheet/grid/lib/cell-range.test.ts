import assert from "node:assert/strict";
import { test } from "node:test";
import type { SheetColumn } from "@bower/api";

import { inBounds, overRowCap, rangeBounds, rangeClears, rangeSize, rangeText, spansCells } from "./cell-range.ts";

const plain = (key: string, immutable = false): SheetColumn => ({ key, label: key, type: "text", kind: "plain", immutable });
const columns = [plain("company"), plain("notes"), plain("source", true)];
const keys = columns.map((column) => column.key);
const rows = [
  { id: "r1", data: { company: "Acme", notes: "said\tyes", source: "feed" }, states: {} },
  { id: "r2", data: { company: "Globex", notes: "", source: "feed" }, states: {} },
  { id: "r3", data: { company: "Initech", notes: 'a "quote"', source: "" }, states: {} },
];
const rowIds = rows.map((row) => row.id);

test("a range is the rectangle between its corners, either way round", () => {
  const range = { anchor: { rowId: "r3", columnKey: "notes" }, head: { rowId: "r1", columnKey: "company" } };
  assert.deepEqual(rangeBounds(keys, rowIds, range), { top: 0, bottom: 2, left: 0, right: 1 });
  // FAILS if a range whose corner is gone keeps highlighting a guess.
  assert.equal(rangeBounds(keys, ["r1", "r2"], range), null);
  const bounds = rangeBounds(keys, rowIds, range)!;
  assert.equal(inBounds(bounds, 1, 1), true);
  assert.equal(inBounds(bounds, 1, 2), false);
});

test("one cell is not a range", () => {
  const one = { anchor: { rowId: "r2", columnKey: "notes" }, head: { rowId: "r2", columnKey: "notes" } };
  assert.equal(spansCells(rangeBounds(keys, rowIds, one)!), false);
  assert.equal(spansCells({ top: 0, bottom: 0, left: 0, right: 1 }), true);
  assert.equal(rangeSize({ top: 0, bottom: 2, left: 0, right: 1 }), 6);
});

test("a range copies as a spreadsheet pastes it", () => {
  // FAILS if a tab or a quote inside a value splits it across cells.
  const text = rangeText(columns, rows, { top: 0, bottom: 2, left: 0, right: 1 });
  assert.equal(text, 'Acme\t"said\tyes"\nGlobex\t\nInitech\ta "quote"');
});

test("a range clears only what a single clear would, row by row", () => {
  // FAILS if a clear reaches a column whose values arrive with the row,
  // or sends a row with nothing to clear.
  const clears = rangeClears(columns, rows, { top: 0, bottom: 2, left: 0, right: 2 });
  assert.deepEqual(clears, [
    { rowId: "r1", keys: ["company", "notes"] },
    { rowId: "r2", keys: ["company"] },
    { rowId: "r3", keys: ["company", "notes"] },
  ]);
});

test("a gesture over the write's row cap says so rather than sending", () => {
  // FAILS if a gesture at the cap is refused, or one past it is sent.
  assert.equal(overRowCap("Paste", 1024, 1024), null);
  assert.equal(overRowCap("Clear", 1025, 1024), "Clear up to 1,024 rows at a time.");
});
