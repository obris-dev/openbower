import assert from "node:assert/strict";
import { test } from "node:test";

import { asTyped, takesLines } from "./cell-lines.ts";

test("only free text spans lines", () => {
  assert.equal(takesLines("text"), true);
  for (const type of ["url", "email", "number", "currency", "date", "datetime", "checkbox"] as const) {
    assert.equal(takesLines(type), false);
  }
});

test("a one-line type takes a pasted block as one line", () => {
  // FAILS if a new line reaches a URL, a number or a date unseen.
  assert.equal(asTyped("url", "https://acme.com\n/about"), "https://acme.com /about");
  assert.equal(asTyped("number", "12\r\n3"), "12 3");
  assert.equal(asTyped("text", "line one\nline two"), "line one\nline two");
});
