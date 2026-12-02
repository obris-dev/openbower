"use client";

import { useCallback, useMemo, useState } from "react";
import type { SheetColumn } from "@bower/api";

import { hasDetails, type CellDraft } from "./lib/details-view";

export type CellRef = { rowId: string; columnKey: string };
/** How a cell came to be the selected one: a press (a click) or a move
 * (an arrow or Tab from the keyboard). */
export const SELECT_HOW = { PRESS: "press", MOVE: "move" } as const;
export type SelectHow = (typeof SELECT_HOW)[keyof typeof SELECT_HOW];

export type CellDetails = {
  /** The cell whose details are open, or null. */
  open: CellRef | null;
  /** Open on this cell whatever its kind (Space, View details, an
   * unconfirmed answer's press); `focus` moves the keyboard into the
   * panel (Enter on a cell the grid edits no text in), since the panel
   * sits after every cell in the page's order. */
  show: (cell: CellRef, focus?: boolean) => void;
  /** The cell whose panel is to take focus once it renders, or null:
   * taken once, so a move that carries the panel along leaves focus on
   * the grid. */
  focusRequest: string | null;
  focusTaken: () => void;
  /** A cell became the selected one: a press on an agent's cell opens
   * its details (Clay's single click) and a press on any other closes
   * them; a move carries an open panel along to any cell it can read. */
  select: (cell: CellRef, how: SelectHow) => void;
  close: () => void;
  /** Each cell's unsaved edit in its details. Held here, not
   * in the panel (a fresh one per cell), so a press elsewhere and back
   * finds the draft where it was left; a reload drops them, as it drops
   * any unsaved edit. */
  drafts: Readonly<Record<string, CellDraft>>;
  setDraft: (cell: CellRef, draft: CellDraft | null) => void;
};

export function cellKey(cell: CellRef): string {
  return `${cell.rowId}:${cell.columnKey}`;
}

/** The sheet's one open cell details: state the sheet owns, because
 * the panel docks beside the grid's scroll region, outside the grid. */
export function useCellDetails(columns: SheetColumn[]): CellDetails {
  const [open, setOpen] = useState<CellRef | null>(null);
  const [drafts, setDrafts] = useState<Record<string, CellDraft>>({});
  const [focusRequest, setFocusRequest] = useState<string | null>(null);
  const show = useCallback((cell: CellRef, focus = false) => {
    setOpen(cell);
    setFocusRequest(focus ? cellKey(cell) : null);
  }, []);
  const focusTaken = useCallback(() => setFocusRequest(null), []);
  const setDraft = useCallback((cell: CellRef, draft: CellDraft | null) => {
    setDrafts((all) => {
      const { [cellKey(cell)]: _dropped, ...rest } = all;
      return draft ? { ...rest, [cellKey(cell)]: draft } : rest;
    });
  }, []);
  const kindOf = useCallback((key: string) => columns.find((column) => column.key === key), [columns]);
  const select = useCallback(
    (cell: CellRef, how: SelectHow) => {
      const column = kindOf(cell.columnKey);
      if (how === SELECT_HOW.PRESS) {
        setOpen(column?.kind === "ai" ? cell : null);
        return;
      }
      setOpen((cur) => (cur && column && hasDetails(column) ? cell : cur));
    },
    [kindOf],
  );
  return useMemo(
    () => ({ open, show, select, close: () => setOpen(null), drafts, setDraft, focusRequest, focusTaken }),
    [open, show, select, drafts, setDraft, focusRequest, focusTaken],
  );
}
