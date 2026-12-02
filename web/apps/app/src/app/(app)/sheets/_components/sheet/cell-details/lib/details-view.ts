import type { RenderableSheetRow, SheetColumn } from "@bower/api";

import { isCheckbox } from "../../../../../_components/cell-checkbox.ts";
import { acceptsPaste } from "../../grid/lib/cell-clipboard.ts";

/** A cell the details panel can read: one that holds a value (a plain
 * or an AI cell). A webhook cell IS its send state, and a kind this
 * build cannot name is not one it can read. */
export function hasDetails(column: SheetColumn): boolean {
  return column.kind === "plain" || column.kind === "ai";
}

/** The key that opens a focused cell's details to read: Space alone.
 * Every other printable key starts an edit (in the grid, or in an AI
 * cell's details; a checkbox cell has none to start), and a chord is
 * the browser's. */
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
  /** Whether the cell is edited here: any column a person may write,
   * an empty cell included (a blank agent answer is the one most often
   * filled by hand). A checkbox's has no text to edit; it is set in the
   * grid. */
  editable: boolean;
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
    editable: !isCheckbox(column) && acceptsPaste(column),
    agent: column.kind === "ai",
  };
}

/** An edit of what a cell shows, typed but not yet saved: `from` is the
 * cell's version (`cellVersion`) when it was opened. */
export type CellDraft = { from: string; text: string };

/** Whether a draft is still live: only against the version it was opened
 * on, so a value landing or a new answer retires it rather than bringing
 * old text back over one the person has not read, the same text included. */
export function isDraftLive(draft: CellDraft | undefined, version: string): draft is CellDraft {
  return draft !== undefined && draft.from === version;
}

/** What one cell holds, as a string that changes whenever its value,
 * state or unconfirmed answer does: the panel re-reads the cell's
 * details on a change, and only then. */
export function cellVersion(row: RenderableSheetRow, key: string): string {
  const entry = row.states?.[key];
  return [row.data[key] ?? "", entry?.state ?? "", entry?.unconfirmed ?? ""].join("|");
}
