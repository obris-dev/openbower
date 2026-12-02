import type { ColumnType } from "@bower/api";

/** Whether a column's values may span lines: free text only. A URL, an
 * address, a number or a date is one line, and the grid shows any value
 * on one, so a new line there is invisible and wrong. */
export function takesLines(type: ColumnType): boolean {
  return type === "text";
}

/** A draft as a column takes it: line breaks become spaces where the
 * type is one line (a pasted block, say). */
export function asTyped(type: ColumnType, text: string): string {
  return takesLines(type) ? text : text.replace(/\r?\n/g, " ");
}
