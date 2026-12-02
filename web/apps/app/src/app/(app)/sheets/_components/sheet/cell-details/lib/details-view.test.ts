import assert from "node:assert/strict";
import { test } from "node:test";

import type { RenderableSheetRow, SheetColumn } from "@bower/api";

import { cellVersion, detailsView, hasDetails, isDraftLive, opensDetails, unconfirmedAnswer } from "./details-view.ts";

const company: SheetColumn = { key: "company", label: "Company", type: "text", kind: "plain", immutable: true };
const founder: SheetColumn = { key: "founder", label: "Founder", type: "text", kind: "ai", immutable: false, node_id: "n", current_fill_id: "" };
const send: SheetColumn = { key: "crm", label: "CRM", type: "text", kind: "webhook", immutable: false, node_id: "n" };
const row = (data: Record<string, string>, states: RenderableSheetRow["states"] = {}): RenderableSheetRow =>
  ({ id: "r", created_at: "", data, states }) as RenderableSheetRow;
const keys = { metaKey: false, ctrlKey: false, altKey: false, shiftKey: false };

test("Space alone opens a cell's details; a chord or another key does not", () => {
  assert.equal(opensDetails({ key: " ", ...keys }), true);
  assert.equal(opensDetails({ key: " ", ...keys, shiftKey: true }), false);
  assert.equal(opensDetails({ key: "a", ...keys }), false);
});

test("a value-holding cell has details, a send cell does not", () => {
  assert.equal(hasDetails(company), true);
  assert.equal(hasDetails(founder), true);
  assert.equal(hasDetails(send), false);
});

test("the row is named by its first plain column, never the cell itself", () => {
  const view = detailsView([company, founder], founder, row({ company: "Acme", founder: "Jane Doe" }));
  assert.deepEqual(view, { rowLabel: "Acme", value: "Jane Doe", unconfirmed: "", editable: true, agent: true });
  assert.equal(detailsView([company, founder], company, row({ company: "Acme" })).rowLabel, "");
});

test("a blank unverified cell reads its unconfirmed answer, a value outranks it", () => {
  const states = { founder: { state: "unverified" as const, tools: {}, unconfirmed: "Jane Doe" } };
  // FAILS if the panel loses the answer the grid shows.
  assert.equal(detailsView([company, founder], founder, row({ company: "Acme" }, states)).unconfirmed, "Jane Doe");
  assert.equal(detailsView([company, founder], founder, row({ founder: "Ann Lee" }, states)).unconfirmed, "");
});

test("a cell's version moves with what it holds, never with another column", () => {
  const before = row({ company: "Acme" }, { founder: { state: "unverified", tools: {}, unconfirmed: "Jane Doe" } });
  const used = row({ company: "Acme", founder: "Jane Doe" }, {});
  const landed = row({ company: "Acme" }, { founder: { state: "no_evidence", tools: {} } });
  const other = row({ company: "Acme Inc" }, { founder: { state: "unverified", tools: {}, unconfirmed: "Jane Doe" } });
  // FAILS if a write, a new state or another column misreads as a change.
  assert.notEqual(cellVersion(before, "founder"), cellVersion(used, "founder"));
  assert.notEqual(cellVersion(before, "founder"), cellVersion(landed, "founder"));
  assert.equal(cellVersion(before, "founder"), cellVersion(other, "founder"));
  // A filled cell carries no state: an edit changes its value alone.
  assert.notEqual(cellVersion(row({ founder: "Jane" }), "founder"), cellVersion(row({ founder: "Janet" }), "founder"));
  const unsure = (answer: string) => row({}, { founder: { state: "unverified", tools: {}, unconfirmed: answer } });
  assert.notEqual(cellVersion(unsure("Jane"), "founder"), cellVersion(unsure("Janet"), "founder"));
});

test("what a writable cell shows is edited in its details, a checkbox's is not", () => {
  const unsure = (column: SheetColumn, answer: string) =>
    detailsView([column], column, row({}, { [column.key]: { state: "unverified", tools: {}, unconfirmed: answer } }));
  assert.equal(unsure(founder, "Jane Doe").editable, true);
  const fit: SheetColumn = { ...founder, key: "fit", type: "checkbox" };
  assert.equal(unsure(fit, "false").editable, false);
  // FAILS if a set answer loses its edit: the grid opens no editor on an AI cell.
  assert.equal(detailsView([founder], founder, row({ founder: "Jane Doe" })).editable, true);
  // FAILS if a plain value loses its edit beside the whole text.
  const notes: SheetColumn = { ...company, key: "notes", immutable: false };
  assert.equal(detailsView([notes], notes, row({ notes: "Met at a conference" })).editable, true);
  // A value that arrives with the row is no one's to edit.
  assert.equal(detailsView([company], company, row({ company: "Acme" })).editable, false);
  // FAILS if a blank agent answer loses its only typed way in: the grid
  // opens no editor on an AI cell.
  assert.equal(detailsView([founder], founder, row({})).editable, true);
});

test("a draft lives only against the version it was opened on", () => {
  const unsure = row({}, { founder: { state: "unverified", tools: {}, unconfirmed: "Jane Doe" } });
  const draft = { from: cellVersion(unsure, "founder"), text: "Jane A. Doe" };
  assert.equal(isDraftLive(draft, cellVersion(unsure, "founder")), true);
  // FAILS if old text comes back over a new answer, or over a value that
  // landed, the very text the draft was opened on included.
  const renamed = row({}, { founder: { state: "unverified", tools: {}, unconfirmed: "John Roe" } });
  assert.equal(isDraftLive(draft, cellVersion(renamed, "founder")), false);
  assert.equal(isDraftLive(draft, cellVersion(row({ founder: "Jane Doe" }), "founder")), false);
  assert.equal(isDraftLive(undefined, cellVersion(unsure, "founder")), false);
});

test("only an agent's blank unverified cell has an unconfirmed answer", () => {
  const unsure = { founder: { state: "unverified" as const, tools: {}, unconfirmed: "Jane Doe" } };
  // FAILS if an edit opens empty on an answer the grid shows.
  assert.equal(unconfirmedAnswer(founder, row({}, unsure)), "Jane Doe");
  assert.equal(unconfirmedAnswer(founder, row({ founder: "Ann Lee" }, unsure)), "");
  assert.equal(unconfirmedAnswer(company, row({}, { company: unsure.founder })), "");
  assert.equal(unconfirmedAnswer(founder, row({}, { founder: { state: "filled", tools: {} } })), "");
});
