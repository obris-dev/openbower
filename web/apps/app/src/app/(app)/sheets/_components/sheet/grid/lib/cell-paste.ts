import type { SheetColumn } from "@bower/api";

import { acceptsPaste } from "./cell-clipboard.ts";
import type { RangeBounds } from "./cell-range.ts";

export type PastePlan = {
  /** One write per row, the cells it sets. */
  writes: { rowId: string; data: Record<string, string> }[];
  /** Cells that did not land: a column no person writes, or past the
   * loaded rows or the columns. */
  skipped: number;
  /** Where the pasted block sits, for the range to show it. */
  bounds: RangeBounds;
};

/** Where a paste lands. A block lays out cell for cell from the top-left
 * corner (the range's, else the focused cell's), going right and down;
 * one value pasted over a range fills every cell of it. A blank field
 * lands nowhere and is not counted as skipped. */
export function planPaste(
  columns: readonly SheetColumn[],
  rowIds: readonly string[],
  corner: { row: number; column: number },
  cells: string[][],
  range: RangeBounds | null,
): PastePlan {
  const single = cells.length === 1 && cells[0]!.length === 1;
  const height = single && range ? range.bottom - range.top + 1 : cells.length;
  const width = single && range ? range.right - range.left + 1 : Math.max(...cells.map((line) => line.length));
  const writes: PastePlan["writes"] = [];
  let skipped = 0;
  for (let down = 0; down < height; down += 1) {
    const rowId = rowIds[corner.row + down];
    const data: Record<string, string> = {};
    for (let across = 0; across < width; across += 1) {
      const value = single ? cells[0]![0]! : cells[down]?.[across];
      // A blank is nothing to paste, never a clear: clearing is its own
      // gesture, and one ruled by `clearable` (a cell being filled).
      if (value === undefined || value.trim() === "") continue;
      const column = columns[corner.column + across];
      if (rowId === undefined || column === undefined || !acceptsPaste(column)) {
        skipped += 1;
        continue;
      }
      data[column.key] = value;
    }
    if (rowId !== undefined && Object.keys(data).length > 0) writes.push({ rowId, data });
  }
  const bottom = Math.min(corner.row + height, rowIds.length) - 1;
  const right = Math.min(corner.column + width, columns.length) - 1;
  return { writes, skipped, bounds: { top: corner.row, bottom, left: corner.column, right } };
}
