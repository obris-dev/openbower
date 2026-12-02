import assert from "node:assert/strict";
import { test } from "node:test";

import { notWrittenSentence } from "./write-summary.ts";

const none = { count: 0, firstReason: null };

test("everything landed says nothing", () => {
  assert.equal(notWrittenSentence("pasted", none, 0), null);
});

test("both kinds of skipped cell are one sentence", () => {
  // FAILS if a paste with both kinds speaks twice, or counts one kind.
  const reason = 'Processed will not take that value: "maybe" is not a checkbox value.';
  assert.equal(
    notWrittenSentence("pasted", { count: 1, firstReason: reason }, 2),
    `3 cells not pasted. ${reason} Others fell past the loaded rows or in a column that can't be edited.`,
  );
  assert.equal(
    notWrittenSentence("pasted", none, 1),
    "1 cell not pasted. It fell past the loaded rows or in a column that can't be edited.",
  );
  assert.equal(notWrittenSentence("cleared", { count: 1200, firstReason: "Bad." }, 0), "1,200 cells not cleared. Bad.");
});

test("a reason with no stop still ends its part", () => {
  // FAILS if the server's reason runs into the next part.
  assert.equal(
    notWrittenSentence("pasted", { count: 1, firstReason: "write true or false" }, 1),
    "2 cells not pasted. write true or false. Others fell past the loaded rows or in a column that can't be edited.",
  );
});
