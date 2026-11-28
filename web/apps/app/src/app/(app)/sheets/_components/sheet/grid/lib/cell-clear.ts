import type { RenderableSheetRow, SheetColumn } from "@bower/api";

import { acceptsPaste } from "./cell-clipboard.ts";

/** Whether a cell can be cleared: a column a person may write, holding
 * something to clear (a value, or an AI cell's record without one: a
 * verdict, an unconfirmed answer), and not being filled right now. A
 * fill in progress lands into a cleared cell, so the clear would undo
 * nothing. The one rule every way of clearing asks (Delete or
 * Backspace, Clear cell, a blank edit). */
export function clearable(column: SheetColumn, row: Pick<RenderableSheetRow, "data" | "states">): boolean {
  if (!acceptsPaste(column)) return false;
  const entry = column.kind === "ai" ? row.states?.[column.key] : undefined;
  if (entry?.state === "pending") return false;
  return (row.data[column.key] ?? "") !== "" || entry !== undefined;
}
