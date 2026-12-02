import assert from "node:assert/strict";
import { test } from "node:test";

import { isCells, parseCells, tsvField } from "./cell-tsv.ts";

test("copied text reads back as the cells it came from", () => {
  assert.deepEqual(parseCells("a\tb\nc\td\n"), [["a", "b"], ["c", "d"]]);
  assert.deepEqual(parseCells("a\r\nb"), [["a"], ["b"]]);
  assert.deepEqual(parseCells('"said\tyes"\t"two\nlines"\t"a ""q"""'), [["said\tyes", "two\nlines", 'a "q"']]);
  assert.deepEqual(parseCells('""\tb'), [["", "b"]]);
  assert.deepEqual(parseCells('""'), [[""]]);
});

test("a leading quote that opens no quoted field is the text's own", () => {
  // FAILS if a value starting with a quote loses its quotes, or an
  // unclosed one swallows the rest of the paste.
  assert.deepEqual(parseCells('"Acme" Inc'), [['"Acme" Inc']]);
  assert.deepEqual(parseCells('"Hello\nworld'), [['"Hello'], ["world"]]);
  assert.deepEqual(parseCells('a "b"'), [['a "b"']]);
});

test("every value survives a copy and a paste", () => {
  // FAILS if the writer quotes by a rule the reader does not share.
  const values = ['"Acme" Inc', '"Hello', 'a "b"', '"x"', "x\ty", "two\nlines", "", "plain"];
  const text = values.map(tsvField).join("\t");
  assert.deepEqual(parseCells(text), [values]);
});

test("one copied cell pastes back as itself, through the paste's own gate", () => {
  // FAILS if a value's quotes come back doubled: the copy quoting by a
  // rule the paste's parse check does not share.
  const pasted = (copied: string) => (isCells(copied) ? parseCells(copied)[0]![0]! : copied);
  for (const value of ['say "hi"', '"x"', '"Acme" Inc', "two\nlines", "x\ty", "plain", 'a "b" c']) {
    assert.equal(pasted(tsvField(value)), value, value);
  }
  // A quote inside a value is left as it is, so the copy reads as itself.
  assert.equal(tsvField('say "hi"'), 'say "hi"');
});
