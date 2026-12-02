"use client";

import { DndContext, closestCenter, type DragEndEvent, type Modifier } from "@dnd-kit/core";
import { useCallback, useEffect, useMemo, useRef, useState, type FocusEvent, type RefObject } from "react";
import { ConfirmDialog, useToast } from "@bower/ui";
import { MAX_ROWS_PER_CELLS_WRITE, type AiColumn, type ColumnType, type SheetColumn, type RenderableSheetRow, type WebhookColumn } from "@bower/api";

import { ConfirmDelete } from "../../../../_components/confirm-delete";
import type { AddColumnKind } from "../add-column";
import type { SearchProviderChoice } from "../fill";
import type { ColumnOutcome } from "../use-columns";
import type { RowOutcome, RowsCellsOutcome, RowWrite } from "../use-rows";
import { SELECT_HOW, type CellDetails } from "../cell-details";
import { Body } from "./body";
import { CellActionsContext, type CellActions, type WriteHow } from "./cell-actions";
import { CellEditingContext, type CellEditing, type EditingCell } from "./cell-editing";
import { CellRangeContext, type CellRangeControls } from "./cell-range";
import { focusCell } from "./focus-cell";
import { HeaderRow } from "./header-row";
import { copiedValueFor, shownText } from "./lib/cell-clipboard";
import { neighbour, type CellAt, type Direction, type Over } from "./lib/cell-navigation";
import { inBounds, overRowCap, rangeBounds, rangeClears, rangeSize, rangeText, spansCells, type CellRange } from "./lib/cell-range";
import { planPaste } from "./lib/cell-paste";
import { isCells, parseCells, tsvField } from "./lib/cell-tsv";
import type { RowSelectionControls } from "./row-selection-controls";
import { GUTTER_WIDTH } from "./lib/column-sizing";
import { clampDragX } from "./lib/drag-bounds";
import { orderAfterDrag } from "./lib/drag-order";
import { RowContextMenu } from "./row-context-menu";
import { columnFill } from "./column-fill";
import { TrackerRow, type SheetFills } from "./tracker-row";
import { useCellClipboard } from "./use-cell-clipboard";
import { useColumnSensors } from "./use-column-sensors";
import { useColumnWidths } from "./use-column-widths";
import { useGridTable } from "./use-grid-table";
import { useVirtualRows } from "./use-virtual-rows";

/** The sheet's grid: fixed-width columns straight from the sheet's
 * schema (types drive rendering only), rows at one fixed height,
 * everything left aligned. The PARENT owns the scroll region (the
 * grid band of the full-bleed layout) and hands it down, so the
 * header sticks to its top, the gutter to its left, and the
 * virtualizer paints only the rows near its viewport. Column widths
 * are this browser's memory per sheet; the column ORDER is the
 * server's, and a drag asks for a reorder rather than holding one.
 * AI cell states ride the ROW itself (RenderableSheetRow.states), so a
 * value and its state can never come from different requests and
 * disagree; `fills` adds the tracker row under the header (one cell
 * per AI column, THE per-column fill surface; the footer keeps only a
 * passive glance). */
export function SheetGrid({
  sheetId,
  scrollRef,
  columns,
  rows,
  fills,
  onAddColumn,
  onReorder,
  onRenameColumn,
  onDeleteColumn,
  onEditWebhook,
  onEditAi,
  pendingColumn,
  onNamePending,
  onSetCells,
  onSetRows,
  onRemoveRow,
  onRemoveRows,
  selection,
  searchProvider = null,
  details,
  logged = false,
  emptyNote,
}: {
  sheetId: string;
  /** A log's grid: each row's Logged time leads the columns. */
  logged?: boolean;
  /** An empty body's line when the rows are a window of the sheet's. */
  emptyNote?: string;
  /** A person's values on one row (a paste); resolves with the outcome
   * so a refusal can be shown in the server's words. Its presence,
   * with `onRemoveRow`, is what arms the right-click menu and the
   * copy and paste keys. */
  onSetCells?: (rowId: string, data: Record<string, string>, how: WriteHow) => Promise<RowOutcome>;
  /** Many rows' values in ONE write (a pasted block, a cleared range). */
  onSetRows?: (writes: RowWrite[], how: WriteHow, placeSkips?: number) => Promise<RowsCellsOutcome>;
  onRemoveRow?: (rowId: string) => Promise<RowOutcome>;
  /** Many rows at once (the ones a cell range spans), asked first here. */
  onRemoveRows?: (rowIds: string[]) => Promise<{ ok: boolean }>;
  /** The sheet's row selection, read and driven here (the gutter's
   * boxes, the header's select all); absent on a grid that cannot
   * select, whose gutter is the row number alone. */
  selection?: RowSelectionControls;
  /** The scroll region the grid lives in; the virtualizer listens to it. */
  scrollRef: RefObject<HTMLDivElement | null>;
  columns: SheetColumn[];
  rows: RenderableSheetRow[];
  /** The deployment's web-search provider once the sheet has fetched it
   * (a rate-limited cell's popover composes the paid-provider nudge). */
  searchProvider?: SearchProviderChoice;
  /** The sheet's open cell details (the panel docks beside the grid):
   * a press or a move on a cell tells it which cell is selected. */
  details?: CellDetails;
  /** Absent on a sheet that cannot be reordered; its presence is what
   * arms both the drag and the header menu's moves. */
  onReorder?: (keys: string[]) => void;
  onRenameColumn?: (key: string, label: string) => void;
  /** A plain column being named before it exists; null when none is. */
  pendingColumn?: { type: ColumnType } | null;
  onNamePending?: (label: string) => void;
  /** Resolves with the outcome, so the confirm tier that asked can
   * render a refusal (a column a webhook waits on) in place. */
  onDeleteColumn?: (column: SheetColumn) => Promise<ColumnOutcome>;
  /** Reopens the Send webhook drawer on an existing webhook column. */
  onEditWebhook?: (column: WebhookColumn) => void;
  /** Opens the AI column's agent: editable when it is the column's own. */
  onEditAi?: (column: AiColumn) => void;
  fills?: SheetFills;
  onAddColumn?: (kind: AddColumnKind) => void;
}) {
  const sensors = useColumnSensors();
  const gridRef = useRef<HTMLDivElement>(null);
  const { loaded, sizing, sizingInfo, onSizingChange, onSizingInfoChange } = useColumnWidths(
    sheetId,
    columns.map((column) => column.key),
  );
  const { headers, widthOf } = useGridTable({
    sheetId,
    columns,
    rows,
    widthsLoaded: loaded,
    sizing,
    sizingInfo,
    onSizingChange,
    onSizingInfoChange,
  });
  // The focused cell's row, from the grid's focus events: the row the
  // virtualizer keeps painted, so focus (and a range's anchor) survives a
  // scroll. A ref, read when the window is worked out: a focus move is
  // not a render.
  const focusedRowRef = useRef<string | null>(null);
  const keepRow = useCallback(() => {
    const rowId = focusedRowRef.current;
    return rowId ? rows.findIndex((row) => row.id === rowId) : -1;
  }, [rows]);
  const { bodyRef, items, totalSize, scrollMargin } = useVirtualRows(rows.length, scrollRef, keepRow);

  // The scroll region's real edges: the header band and the tracker
  // row stick to its top and the gutter to its left, so a cell
  // scrolled "into view" by a key would land under them. Scroll
  // padding tells the browser where the edges are; measured, since
  // the tracker's height follows its content, and kept current as
  // the bands change size.
  useEffect(() => {
    const scroller = scrollRef.current;
    const grid = gridRef.current;
    if (!scroller || !grid) return;
    const bands = grid.querySelectorAll<HTMLElement>("[data-sticky-top]");
    const measure = () => {
      let top = 0;
      bands.forEach((band) => {
        top += band.offsetHeight;
      });
      scroller.style.scrollPaddingTop = `${top}px`;
      scroller.style.scrollPaddingLeft = `${GUTTER_WIDTH}px`;
    };
    measure();
    const observer = new ResizeObserver(measure);
    bands.forEach((band) => observer.observe(band));
    return () => {
      observer.disconnect();
      scroller.style.scrollPaddingTop = "";
      scroller.style.scrollPaddingLeft = "";
    };
    // Re-measured when the tracker row can come or go (an AI column
    // added or removed, the fills attached), not only on resize.
  }, [scrollRef, fills, columns]);

  // The grid is the bound, so a column cannot be carried off the
  // sheet and left somewhere it has no meaning. The grid's rect
  // spans the gutter, a log's Logged and the trailing cell as well, so a header
  // still travels over both; what this stops is the unbounded case,
  // not travel within the sheet. Auto scroll keeps working, since
  // that rect covers the whole grid and not just its visible part.
  // y is pinned because a column reorder is horizontal by definition:
  // lifting one out of its row says nothing about where it lands.
  const boundToGrid = useCallback<Modifier>(({ transform, draggingNodeRect }) => {
    const bounds = gridRef.current?.getBoundingClientRect();
    // No rect yet means no bound to apply, never a bound of zero.
    if (!draggingNodeRect || !bounds) return { ...transform, y: 0 };
    return { ...transform, x: clampDragX(transform.x, draggingNodeRect, bounds), y: 0 };
  }, []);

  function onDragEnd(event: DragEndEvent) {
    const keys = orderAfterDrag(columns, event);
    if (keys) onReorder?.(keys);
  }

  // The tracker row exists only once an AI column does: a sheet of
  // plain columns has no fill state to track, and an all-empty row
  // would be dead height between header and rows.
  const tracker = fills !== undefined && columns.some((column) => column.kind === "ai") ? fills : undefined;

  // The cell verbs, one object for the menu and the keys alike. Copy
  // reads the value off the row this grid holds; paste reads the
  // clipboard and hands the value to the sheet's write; delete asks
  // first, in the dialog below. A grid handed no write has no verbs.
  const clipboard = useCellClipboard();
  const toast = useToast();
  // The row whose delete is being confirmed, and whether the delete
  // is in flight: ONE state, so a busy question on no row is
  // impossible. The menu that asked is gone by the time the question
  // shows, so it is a dialog and not a strip in a row; the selection
  // bar asks the same way, for its own reason (its doc).
  const [confirming, setConfirming] = useState<{ rowIds: string[]; columnKey: string | null; busy: boolean } | null>(
    null,
  );
  // Where focus lands once a row is gone: the dialog returns it to the
  // menu item that asked, which left with the menu, so a keyboard
  // user would land on nothing. The same column in the next row (the
  // previous one at the end of the sheet) takes it, after the dialog
  // has closed and given focus back.
  const [landing, setLanding] = useState<{ rowId: string; columnKey: string | null } | null>(null);
  useEffect(() => {
    if (!landing || confirming !== null) return;
    const frame = requestAnimationFrame(() => {
      focusCell(bodyRef.current, landing.rowId, landing.columnKey);
      setLanding(null);
    });
    return () => cancelAnimationFrame(frame);
  }, [landing, confirming, bodyRef]);
  // The cell being typed into; the editor holds the draft.
  const [editing, setEditing] = useState<EditingCell | null>(null);
  const cellEditing = useMemo<CellEditing | null>(() => {
    if (!onSetCells) return null;
    return {
      editing,
      start: setEditing,
      done: (cell) =>
        setEditing((prev) =>
          prev && prev.rowId === cell.rowId && prev.columnKey === cell.columnKey ? null : prev,
        ),
    };
  }, [onSetCells, editing]);
  // The rows a key can move through: the loaded ones.
  const rowIds = useMemo(() => rows.map((row) => row.id), [rows]);
  // The grid's root found by its mark, not a ref: the verbs object
  // that carries this is read at render, and a ref read inside it
  // would mark the whole object as one (the compiler's rule).
  const focusNeighbour = useCallback(
    (rowId: string, columnKey: string, direction: Direction, over: Over = "all"): boolean => {
      const target = neighbour(columns, rowIds, { rowId, columnKey }, direction, over);
      const root = document.querySelector(`[data-grid-id="${sheetId}"]`);
      const moved = target !== null && focusCell(root, target.rowId, target.columnKey);
      if (moved) details?.select(target, SELECT_HOW.MOVE);
      return moved;
    },
    [columns, rowIds, sheetId, details],
  );
  const writeRows = useCallback(
    async (writes: RowWrite[], how: WriteHow, placeSkips = 0) => {
      if (onSetRows && (writes.length > 0 || placeSkips > 0)) await onSetRows(writes, how, placeSkips);
    },
    [onSetRows],
  );
  // The cell range: state here, since copying and clearing it read the
  // rows and columns this grid holds.
  const [range, setRange] = useState<CellRange | null>(null);
  const keys = useMemo(() => columns.map((column) => column.key), [columns]);
  const bounds = useMemo(() => (range ? rangeBounds(keys, rowIds, range) : null), [keys, rowIds, range]);
  const cellRange = useMemo<CellRangeControls | null>(() => {
    if (!onSetCells) return null;
    const live = bounds !== null && spansCells(bounds) ? bounds : null;
    const rowIndex = new Map(rowIds.map((id, index) => [id, index]));
    const keyIndex = new Map(keys.map((key, index) => [key, index]));
    // The cell of this grid that has focus, read when a gesture asks.
    function focusedCell(): CellAt | null {
      const root = document.querySelector(`[data-grid-id="${sheetId}"]`);
      const active = document.activeElement;
      if (!(active instanceof HTMLElement) || !root?.contains(active)) return null;
      const { rowId, columnKey } = active.dataset;
      return rowId && columnKey ? { rowId, columnKey } : null;
    }
    // The far corner scrolled to without taking focus from the anchor.
    function reveal(cell: CellAt) {
      const root = document.querySelector(`[data-grid-id="${sheetId}"]`);
      const target = root?.querySelector(`[data-row-id="${cell.rowId}"][data-column-key="${cell.columnKey}"]`);
      target?.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    return {
      has: (rowId, columnKey) => {
        if (!live) return false;
        const row = rowIndex.get(rowId);
        const key = keyIndex.get(columnKey);
        return row !== undefined && key !== undefined && inBounds(live, row, key);
      },
      active: live !== null,
      size: live ? rangeSize(live) : 0,
      rowCount: live ? live.bottom - live.top + 1 : 0,
      deleteRows: () => {
        if (!live || !onRemoveRows) return;
        const spanned = rowIds.slice(live.top, live.bottom + 1);
        setConfirming({ rowIds: spanned, columnKey: range?.anchor.columnKey ?? null, busy: false });
      },
      // Counted when the menu asks (it renders only while open), not on
      // every render over the whole range.
      clearCount: () => {
        if (!live) return 0;
        const clears = rangeClears(columns, rows, live);
        return clears.reduce((count, clear) => count + clear.keys.length, 0);
      },
      // The anchor is the cell that has focus now: focus in the details,
      // the editor or the title is no anchor, and the press is a plain one.
      extendTo: (cell) => {
        const anchor = focusedCell();
        if (!anchor) return false;
        setRange({ anchor, head: cell });
        return true;
      },
      extendBy: (from, direction) => {
        const continues = range !== null && sameCell(range.anchor, from);
        const head = continues ? range.head : from;
        const next = neighbour(columns, rowIds, head, direction);
        if (!next) return;
        setRange({ anchor: from, head: next });
        reveal(next);
      },
      collapse: () => setRange(null),
      copy: () => {
        if (live) void clipboard.copy(rangeText(columns, rows, live));
      },
      clear: () => {
        if (!live) return;
        const clears = rangeClears(columns, rows, live);
        // One write for the whole range: a blank clears its cell.
        const writes = clears.map(({ rowId, keys: cleared }) => {
          const blanks = Object.fromEntries(cleared.map((key) => [key, ""]));
          return { rowId, data: blanks };
        });
        const tooMany = overRowCap("Clear", writes.length, MAX_ROWS_PER_CELLS_WRITE);
        if (tooMany) {
          toast.error(tooMany);
          return;
        }
        void writeRows(writes, "clear");
      },
    };
  }, [onSetCells, onRemoveRows, bounds, rowIds, keys, columns, rows, range, sheetId, clipboard, writeRows, toast]);
  const actions = useMemo<CellActions | null>(() => {
    if (!onSetCells || !onRemoveRow) return null;
    // One route for a value reaching one cell, typed or pasted; a block
    // or a range is one many-row write (`writeRows`).
    function writeCell(rowId: string, columnKey: string, value: string, how: WriteHow): Promise<RowOutcome> {
      return onSetCells!(rowId, { [columnKey]: value }, how);
    }
    return {
      copy: (rowId, columnKey) => {
        const column = columns.find((entry) => entry.key === columnKey);
        const row = rows.find((entry) => entry.id === rowId);
        if (!column || !row) return;
        const value = copiedValueFor(column, shownText(row, columnKey));
        // Quoted as a spreadsheet quotes it, so a value with a line break
        // pastes back into one cell.
        if (value !== null) void clipboard.copy(tsvField(value));
      },
      paste: (rowId, columnKey) => {
        void (async () => {
          const text = await clipboard.read();
          if (text === null) return;
          const live = bounds !== null && spansCells(bounds) ? bounds : null;
          // Copied cells (by the copy's own quoting rule) are parsed;
          // any other text is one value, written as it reads.
          const block = isCells(text);
          if (!block && !live) {
            await writeCell(rowId, columnKey, text, "paste");
            return;
          }
          const cells = block ? parseCells(text) : [[text]];
          if (cells.length === 0) return;
          // A block, or a value over a range: laid out from the top-left.
          const corner = live
            ? { row: live.top, column: live.left }
            : { row: rowIds.indexOf(rowId), column: keys.indexOf(columnKey) };
          if (corner.row === -1 || corner.column === -1) return;
          const plan = planPaste(columns, rowIds, corner, cells, live);
          // Said before anything moves: nothing of an oversize paste lands.
          const tooMany = overRowCap("Paste", plan.writes.length, MAX_ROWS_PER_CELLS_WRITE);
          if (tooMany) {
            toast.error(tooMany);
            return;
          }
          const top = rowIds[plan.bounds.top];
          const bottom = rowIds[plan.bounds.bottom];
          const left = keys[plan.bounds.left];
          const right = keys[plan.bounds.right];
          // The block shows as a range anchored at its top-left, where
          // focus moves, so the range belongs to the focused cell.
          if (top && bottom && left && right && (top !== bottom || left !== right)) {
            setRange({ anchor: { rowId: top, columnKey: left }, head: { rowId: bottom, columnKey: right } });
            focusCell(document.querySelector(`[data-grid-id="${sheetId}"]`), top, left);
          }
          // The cells it could not place are said with the write's answer.
          await writeRows(plan.writes, "paste", plan.skipped);
        })();
      },
      write: (rowId, columnKey, value) => writeCell(rowId, columnKey, value, "typed"),
      // The wire's clear is a blank value.
      clear: (rowId, columnKey) => writeCell(rowId, columnKey, "", "clear"),
      toggle: (rowId, columnKey, value) => writeCell(rowId, columnKey, value, "toggle"),
      focusNeighbour,
      deleteRow: (rowId, columnKey) => setConfirming({ rowIds: [rowId], columnKey, busy: false }),
      openDetails: (rowId, columnKey, focus) => details?.show({ rowId, columnKey }, focus),
      editDetails: (rowId, columnKey, draft) => {
        details?.setDraft({ rowId, columnKey }, draft);
        details?.show({ rowId, columnKey });
      },
      closeDetails: () => {
        if (!details?.open) return false;
        details.close();
        return true;
      },
      select: (rowId, columnKey, how) => details?.select({ rowId, columnKey }, how),
    };
  }, [onSetCells, onRemoveRow, columns, rows, clipboard, focusNeighbour, details, bounds, rowIds, keys, toast, sheetId, writeRows]);

  // A cell taking focus is the cursor: its row stays painted. A range
  // belongs to its anchor, so focus landing on any other cell (Tab, a
  // delete's landing, a new row) drops it; a Shift+press keeps focus
  // where it was.
  function onGridFocus(event: FocusEvent<HTMLDivElement>) {
    const { rowId, columnKey } = (event.target as HTMLElement).dataset;
    if (!rowId || !columnKey) return;
    const cell = { rowId, columnKey };
    focusedRowRef.current = rowId;
    setRange((current) => (current && !sameCell(current.anchor, cell) ? null : current));
  }

  function confirmDelete() {
    if (!confirming) return;
    const { rowIds: doomed, columnKey } = confirming;
    // Focus lands on the first row past the last one going, else the one
    // before the first.
    const first = rows.findIndex((row) => row.id === doomed[0]);
    const last = rows.findIndex((row) => row.id === doomed[doomed.length - 1]);
    const neighbour = rows[last + 1] ?? rows[first - 1] ?? null;
    void (async () => {
      setConfirming({ rowIds: doomed, columnKey, busy: true });
      const one = doomed.length === 1 ? doomed[0] : undefined;
      const outcome = one !== undefined ? await onRemoveRow?.(one) : await onRemoveRows?.(doomed);
      // Gone or refused, the question is answered either way: a
      // refusal is the sheet's toast, and the rows stay as they were.
      setConfirming(null);
      if (!outcome?.ok) return;
      setRange(null);
      if (neighbour) setLanding({ rowId: neighbour.id, columnKey });
    })();
  }

  const body = (
    <Body
      bodyRef={bodyRef}
      rows={rows}
      items={items}
      totalSize={totalSize}
      scrollMargin={scrollMargin}
      headers={headers}
      widthOf={widthOf}
      searchProvider={searchProvider}
      selection={selection}
      pendingColumn={pendingColumn != null}
      logged={logged}
      emptyNote={emptyNote}
    />
  );

  return (
    // closestCenter over a horizontal strip: the pointer sits inside
    // one header cell at a time, so the nearest centre IS the column
    // being displaced.
    <DndContext sensors={sensors} collisionDetection={closestCenter} modifiers={[boundToGrid]} onDragEnd={onDragEnd}>
      {/* overflow-clip (never hidden, which would make this the scroll
          container the sticky bands look for): the resize guide runs
          down the grid and must stop at its bottom edge rather than
          stretch the scroll region's extent under the pointer. */}
      <div
        ref={gridRef}
        data-grid-id={sheetId}
        onFocus={onGridFocus}
        className="relative isolate w-max min-w-full overflow-clip text-sm"
      >
        <HeaderRow
          headers={headers}
          widthOf={widthOf}
          columns={columns}
          onReorder={onReorder}
          onRenameColumn={onRenameColumn}
          onDeleteColumn={onDeleteColumn}
          onEditWebhook={onEditWebhook}
          onEditAi={onEditAi}
          fillOf={tracker && ((column) => columnFill(column, tracker))}
          pendingColumn={pendingColumn}
          onNamePending={onNamePending}
          onAddColumn={onAddColumn}
          selection={selection}
          logged={logged}
        />
        {tracker && (
          <TrackerRow
            headers={headers}
            widthOf={widthOf}
            fills={tracker}
            pendingColumn={pendingColumn != null}
            logged={logged}
          />
        )}
        {/* The menu wraps the body whatever it holds: a press on the
            empty sheet's one line finds no row and opens nothing, and
            the body keeps one parent across the zero-rows edge instead
            of being remounted there. */}
        <CellActionsContext.Provider value={actions}>
          <CellEditingContext.Provider value={cellEditing}>
            <CellRangeContext.Provider value={cellRange}>
            {actions ? (
              <RowContextMenu columns={columns} rows={rows} actions={actions}>
                {body}
              </RowContextMenu>
            ) : (
              body
            )}
            </CellRangeContext.Provider>
          </CellEditingContext.Provider>
        </CellActionsContext.Provider>
        <ConfirmDialog open={confirming !== null} onClose={() => !confirming?.busy && setConfirming(null)}>
          <ConfirmDelete
            layout="dialog"
            question={(confirming?.rowIds.length ?? 1) > 1 ? `Delete ${confirming!.rowIds.length} rows?` : "Delete row?"}
            consequence={
              (confirming?.rowIds.length ?? 1) > 1
                ? "Are you sure you want to delete these rows?"
                : "Are you sure you want to delete this row?"
            }
            busy={confirming?.busy}
            onCancel={() => setConfirming(null)}
            onDelete={confirmDelete}
          />
        </ConfirmDialog>
      </div>
    </DndContext>
  );
}

function sameCell(a: CellAt, b: CellAt): boolean {
  return a.rowId === b.rowId && a.columnKey === b.columnKey;
}
