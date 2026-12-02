"use client";

import { createContext, useContext } from "react";

import type { CellAt, Direction } from "./lib/cell-navigation";

/** The grid's one cell range: a rectangle from the focused cell to
 * where a Shift+click or Shift+arrow reached, copied or cleared as one.
 * Focus stays on its anchor, so the keys still land on a cell. */
export type CellRangeControls = {
  /** Whether a cell is inside a range of more than one cell. */
  has: (rowId: string, columnKey: string) => boolean;
  /** A range of more than one cell is out. */
  active: boolean;
  /** How many cells it covers, and how many of them a clear would empty
   * (Clear cells is off at 0); 0 with no range. */
  size: number;
  clearCount: () => number;
  /** How many rows it spans, and asking to delete them all. */
  rowCount: number;
  deleteRows: () => void;
  /** Stretch a range to this cell from the cell that has focus, its
   * anchor; false when no cell of the grid has focus (the press is then a
   * plain one). */
  extendTo: (cell: CellAt) => boolean;
  /** Move the range's far corner one step; a range anchored anywhere
   * but this cell starts over from it. */
  extendBy: (from: CellAt, direction: Direction) => void;
  collapse: () => void;
  /** Copy the range as a spreadsheet pastes it. */
  copy: () => void;
  /** Clear every cell in the range a single clear would. */
  clear: () => void;
};

export const CellRangeContext = createContext<CellRangeControls | null>(null);

export function useCellRange(): CellRangeControls | null {
  return useContext(CellRangeContext);
}
