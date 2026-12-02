import type { RenderableSheetRow, SheetColumn } from "@bower/api";

import { isCheckbox } from "../../../../../_components/cell-checkbox.ts";

/** A cell the details panel can read: one that holds a value (a plain
 * or an AI cell). A webhook cell IS its send state, and a kind this
 * build cannot name is not one it can read. */
export function hasDetails(column: SheetColumn): boolean {
  return column.kind === "plain" || column.kind === "ai";
}

/** The key that opens a focused cell's details: Space alone. Every other
 * printable key still starts an edit (a checkbox cell has none to
 * start), and a chord is the browser's. */
export function opensDetails(event: { key: string; metaKey: boolean; ctrlKey: boolean; altKey: boolean; shiftKey: boolean }): boolean {
  return event.key === " " && !event.metaKey && !event.ctrlKey && !event.altKey && !event.shiftKey;
}

export type DetailsView = {
  /** The row as a person names it: its first plain column's value. */
  rowLabel: string;
  /** The value on the sheet ("" when the cell holds none). */
  value: string;
  /** An unverified cell's answer, shown in place of a value. */
  unconfirmed: string;
  /** Whether the unconfirmed answer can be fixed before it is used: a
   * checkbox's has no text to fix; it is used, then set in the grid. */
  fixable: boolean;
  /** Whether an agent fills the cell, so its run has something to say. */
  agent: boolean;
};

/** A cell's unconfirmed answer: what an agent's cell shows, faint, in
 * place of a value it does not hold. "" on any other cell. */
export function unconfirmedAnswer(column: SheetColumn, row: Pick<RenderableSheetRow, "data" | "states">): string {
  if (column.kind !== "ai" || row.data[column.key]) return "";
  const entry = row.states?.[column.key];
  return entry?.state === "unverified" ? (entry.unconfirmed ?? "") : "";
}

export function detailsView(columns: SheetColumn[], column: SheetColumn, row: RenderableSheetRow): DetailsView {
  const named = columns.find((entry) => entry.kind === "plain" && entry.key !== column.key && row.data[entry.key]);
  const value = row.data[column.key] ?? "";
  const unconfirmed = unconfirmedAnswer(column, row);
  return {
    rowLabel: named ? (row.data[named.key] ?? "") : "",
    value,
    unconfirmed,
    fixable: unconfirmed !== "" && !isCheckbox(column),
    agent: column.kind === "ai",
  };
}

/** A fix of an unconfirmed answer, typed but not yet saved: `from` is
 * the answer it was opened on. */
export type AnswerFix = { from: string; text: string };

/** Whether a fix is still live: only against the answer it was opened
 * on, so a value landing or a new answer retires it rather than
 * bringing old text back over an answer the person has not read. */
export function isFixing(fix: AnswerFix | undefined, unconfirmed: string): fix is AnswerFix {
  return fix !== undefined && unconfirmed !== "" && fix.from === unconfirmed;
}

/** What one cell holds, as a string that changes whenever its value,
 * state or unconfirmed answer does: the panel re-reads the cell's
 * details on a change, and only then. */
export function cellVersion(row: RenderableSheetRow, key: string): string {
  const entry = row.states?.[key];
  return [row.data[key] ?? "", entry?.state ?? "", entry?.unconfirmed ?? ""].join("|");
}
