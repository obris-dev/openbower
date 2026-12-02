import assert from "node:assert/strict";
import { test } from "node:test";
import type { SheetColumn } from "@bower/api";

import { planPaste } from "./cell-paste.ts";

const plain = (key: string, immutable = false): SheetColumn => ({ key, label: key, type: "text", kind: "plain", immutable });
const columns = [plain("company"), plain("notes"), plain("source", true), plain("stage")];
const rowIds = ["r1", "r2", "r3"];

test("a block lands cell for cell from its corner, one write per row", () => {
  const plan = planPaste(columns, rowIds, { row: 0, column: 0 }, [["Acme", "met"], ["Globex", "call"]], null);
  assert.deepEqual(plan.writes, [
    { rowId: "r1", data: { company: "Acme", notes: "met" } },
    { rowId: "r2", data: { company: "Globex", notes: "call" } },
  ]);
  assert.equal(plan.skipped, 0);
  assert.deepEqual(plan.bounds, { top: 0, bottom: 1, left: 0, right: 1 });
});

test("cells on a read-only column or past the edge are skipped and counted", () => {
  // FAILS if a paste writes a column whose values arrive with the row,
  // or drops cells past the edge without saying so.
  const plan = planPaste(columns, rowIds, { row: 2, column: 1 }, [["a", "b", "c"], ["d", "e", "f"]], null);
  assert.deepEqual(plan.writes, [{ rowId: "r3", data: { notes: "a", stage: "c" } }]);
  assert.equal(plan.skipped, 4);
});

test("one value pasted over a range fills every writable cell of it", () => {
  const plan = planPaste(columns, rowIds, { row: 0, column: 1 }, [["done"]], { top: 0, bottom: 1, left: 1, right: 3 });
  assert.deepEqual(plan.writes, [
    { rowId: "r1", data: { notes: "done", stage: "done" } },
    { rowId: "r2", data: { notes: "done", stage: "done" } },
  ]);
  assert.equal(plan.skipped, 2);
});

test("a blank field in a block is nothing to paste, never a clear", () => {
  // FAILS if a blank in a copied block empties the cell it lands on.
  const plan = planPaste(columns, rowIds, { row: 0, column: 0 }, [["Acme", ""], ["", " "], ["Initech", "x"]], null);
  assert.deepEqual(plan.writes, [
    { rowId: "r1", data: { company: "Acme" } },
    { rowId: "r3", data: { company: "Initech", notes: "x" } },
  ]);
  assert.equal(plan.skipped, 0);
});
