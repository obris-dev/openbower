import assert from "node:assert/strict";
import { test } from "node:test";

import { cellCheckbox } from "./cell-checkbox.ts";

test("a checkbox's stored value reads as Yes or No", () => {
  // FAILS if the details panel or an unconfirmed answer shows "true".
  assert.equal(cellCheckbox("checkbox", "true"), "Yes");
  assert.equal(cellCheckbox("checkbox", "false"), "No");
});

test("anything else renders as stored", () => {
  assert.equal(cellCheckbox("checkbox", "maybe"), null);
  assert.equal(cellCheckbox("checkbox", ""), null);
  assert.equal(cellCheckbox("text", "true"), null);
});
