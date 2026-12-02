import type { RenderableSheetRow, SheetColumn } from "@bower/api";

import { clearable } from "./cell-clear.ts";
import { copiedValueFor, shownText } from "./cell-clipboard.ts";
import type { CellAt } from "./cell-navigation.ts";
import { tsvField } from "./cell-tsv.ts";

/** A rectangle of cells: where it started (the focused cell, which
 * keeps focus) and the corner a Shift+click or Shift+arrow moved to. */
export type CellRange = { anchor: CellAt; head: CellAt };

/** The rectangle as indexes into the loaded rows and the columns, both
 * ends included. */
export type RangeBounds = { top: number; bottom: number; left: number; right: number };

/** Where a range sits now: null once either corner is gone (a row
 * deleted, or no longer among the loaded rows, a column removed), so a
 * stale range is no range rather than a guess. */
export function rangeBounds(keys: readonly string[], rowIds: readonly string[], range: CellRange): RangeBounds | null {
  const anchorRow = rowIds.indexOf(range.anchor.rowId);
  const headRow = rowIds.indexOf(range.head.rowId);
  const anchorKey = keys.indexOf(range.anchor.columnKey);
  const headKey = keys.indexOf(range.head.columnKey);
  if (anchorRow === -1 || headRow === -1 || anchorKey === -1 || headKey === -1) return null;
  return {
    top: Math.min(anchorRow, headRow),
    bottom: Math.max(anchorRow, headRow),
    left: Math.min(anchorKey, headKey),
    right: Math.max(anchorKey, headKey),
  };
}

export function inBounds(bounds: RangeBounds, rowIndex: number, keyIndex: number): boolean {
  return rowIndex >= bounds.top && rowIndex <= bounds.bottom && keyIndex >= bounds.left && keyIndex <= bounds.right;
}

/** What a gesture over more rows than one write may name says instead of
 * sending: it is never split, so it stays one write. Null within the cap. */
export function overRowCap(verb: "Paste" | "Clear", rows: number, cap: number): string | null {
  if (rows <= cap) return null;
  return `${verb} up to ${cap.toLocaleString("en-US")} rows at a time.`;
}

/** How many cells a range covers. */
export function rangeSize(bounds: RangeBounds): number {
  return (bounds.bottom - bounds.top + 1) * (bounds.right - bounds.left + 1);
}

/** Whether a range covers more than its one focused cell: a single cell
 * is the cell's own copy and clear, never a range's. */
export function spansCells(bounds: RangeBounds): boolean {
  return bounds.bottom > bounds.top || bounds.right > bounds.left;
}

/** The range as a spreadsheet pastes it: one line per row, a tab
 * between cells, each cell what a single copy of it gives (a cell that
 * holds no value, a webhook's, an empty field). */
export function rangeText(
  columns: readonly SheetColumn[],
  rows: readonly Pick<RenderableSheetRow, "data" | "states">[],
  bounds: RangeBounds,
): string {
  const picked = columns.slice(bounds.left, bounds.right + 1);
  const lines: string[] = [];
  for (const row of rows.slice(bounds.top, bounds.bottom + 1)) {
    const fields = picked.map((column) => tsvField(copiedValueFor(column, shownText(row, column.key)) ?? ""));
    lines.push(fields.join("\t"));
  }
  return lines.join("\n");
}

/** The cells a range clears, row by row: only the ones a single clear
 * would (`clearable`), and only the rows holding one. */
export function rangeClears(
  columns: readonly SheetColumn[],
  rows: readonly Pick<RenderableSheetRow, "id" | "data" | "states">[],
  bounds: RangeBounds,
): { rowId: string; keys: string[] }[] {
  const picked = columns.slice(bounds.left, bounds.right + 1);
  const clears: { rowId: string; keys: string[] }[] = [];
  for (const row of rows.slice(bounds.top, bounds.bottom + 1)) {
    const keys = picked.filter((column) => clearable(column, row)).map((column) => column.key);
    if (keys.length > 0) clears.push({ rowId: row.id, keys });
  }
  return clears;
}
