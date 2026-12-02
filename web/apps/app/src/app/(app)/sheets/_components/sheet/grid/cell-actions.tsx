"use client";

import { createContext, useContext } from "react";
import type { CellDraft, SelectHow } from "../cell-details";

import type { RowOutcome } from "../use-rows";
import type { Direction, Over } from "./lib/cell-navigation";

/** How a value reached a cell, for the sheet's toast to name the act
 * it refused. */
export type WriteHow = "paste" | "typed" | "toggle" | "clear";

/** The verbs a cell answers to, by row and column: the ones the
 * right-click menu offers, reached from the keyboard on a focused
 * cell, plus the typed write, the clear, the moves between cells and
 * the details panel. Provided
 * once by the orchestrator so a cell three levels down does not carry
 * them as props. Absent (null) on a grid that cannot write, where a
 * cell binds nothing. */
export type CellActions = {
  copy: (rowId: string, columnKey: string) => void;
  paste: (rowId: string, columnKey: string) => void;
  /** A typed value on a cell: the sheet's write on a row, or the row's
   * creation when the cell is the add row's. Resolves with the outcome
   * so the editor can stay open on a refusal. */
  write: (rowId: string, columnKey: string, value: string) => Promise<RowOutcome>;
  /** Empty a cell (Delete or Backspace, Clear cell, a blank edit): its
   * value and its record go, so an AI cell is left to fill again. The
   * caller has asked `clearable` first. */
  clear: (rowId: string, columnKey: string) => Promise<RowOutcome>;
  /** A checkbox cell's box or Enter writing the other value; its own
   * gesture, so a refusal names a change rather than an edit. */
  toggle: (rowId: string, columnKey: string, value: string) => Promise<RowOutcome>;
  /** Focus the cell one step away, over every column (the arrows) or
   * the editable ones (Tab); false at an edge, so a key there can fall
   * through to the browser (the scroll, the page's own order). */
  focusNeighbour: (rowId: string, columnKey: string, direction: Direction, over?: Over) => boolean;
  /** The column is where focus returns after the row is gone (null
   * from the gutter or the trailing cell: the row's first cell). */
  deleteRow: (rowId: string, columnKey: string | null) => void;
  /** Open the cell's details panel (Space, View details, an
   * unconfirmed answer's press); `focus` moves the keyboard into it. */
  openDetails: (rowId: string, columnKey: string, focus?: boolean) => void;
  /** Open the cell's details on an edit already started (F2 or typing on
   * an AI cell, whose answer is edited there): its box takes focus. */
  editDetails: (rowId: string, columnKey: string, draft: CellDraft) => void;
  /** Close the details panel (Escape on a cell); false when none was
   * open, so the key is left to whatever else wants it. */
  closeDetails: () => boolean;
  /** A press on a cell: an agent's cell opens its details, any other
   * closes them. */
  select: (rowId: string, columnKey: string, how: SelectHow) => void;
};

export const CellActionsContext = createContext<CellActions | null>(null);

export function useCellActions(): CellActions | null {
  return useContext(CellActionsContext);
}
