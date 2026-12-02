import assert from "node:assert/strict";
import { test } from "node:test";

import { EDITOR_MAX_HEIGHT, EDITOR_WIDTH, placeEditor } from "./editor-placement.ts";

const area = { top: 100, bottom: 1000, left: 50, right: 1500 };
const cell = (top: number, left: number, width = 200) => ({ top, bottom: top + 35, left, right: left + width });

test("the box grows down and right where there is room", () => {
  const place = placeEditor(cell(200, 300), area);
  assert.deepEqual(place, { up: false, leftward: false, maxHeight: EDITOR_MAX_HEIGHT, width: EDITOR_WIDTH });
});

test("near the grid's bottom the box grows up, capped by the room above", () => {
  // FAILS if a last row's box is cut at the grid's bottom.
  const place = placeEditor(cell(950, 300), area);
  assert.equal(place.up, true);
  assert.equal(place.maxHeight, EDITOR_MAX_HEIGHT);
  const short = { ...area, bottom: 240 };
  // A short sheet: less room both ways, so the larger, capped by it.
  const tight = placeEditor(cell(120, 300), short);
  assert.equal(tight.up, false);
  assert.equal(tight.maxHeight, 120);
  assert.equal(placeEditor(cell(170, 300), short).maxHeight, 105);
});

test("near the grid's right edge the box reaches left, never narrower than its cell", () => {
  // FAILS if the last column's box (and its icon) is cut at the right.
  const place = placeEditor(cell(200, 1300), area);
  assert.equal(place.leftward, true);
  assert.equal(place.width, EDITOR_WIDTH);
  const narrow = { ...area, left: 1300 };
  assert.equal(placeEditor(cell(200, 1300), narrow).width, 200);
});
