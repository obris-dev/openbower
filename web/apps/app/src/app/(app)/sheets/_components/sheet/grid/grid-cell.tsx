"use client";

import type { SheetColumn, RenderableSheetRow } from "@bower/api";
import { cn, LocalTime, TIME_FORMAT } from "@bower/ui";
import { Mail, SquareArrowOutUpRight } from "lucide-react";

import { useRef, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";

import { cellHref, cellLinkIsExternal } from "../../../../_components/cell-link";
import { cellMoment } from "../../../../_components/cell-moment";
import { cellNumber } from "../../../../_components/cell-number";
import { cellVersion, hasDetails, opensDetails, SELECT_HOW, unconfirmedAnswer } from "../cell-details";
import { AiCellState, DegradedToolMark, isDegradedFill, type SearchProviderChoice } from "../fill";
import { WebhookCellState } from "../send-webhook";
import { useCellActions } from "./cell-actions";
import { useCellEditing } from "./cell-editing";
import { CellEditor } from "./cell-editor";
import { useCellRange } from "./cell-range";
import { CheckboxValue, useCheckboxToggle } from "./checkbox-cell";
import { isCheckbox, showsBox } from "./lib/cell-checkbox";
import { clearable } from "./lib/cell-clear";
import { acceptsPaste } from "./lib/cell-clipboard";
import { isEditable, type Direction } from "./lib/cell-navigation";
import { UnconfirmedAnswer } from "./unconfirmed-answer";
import type { CellWidth } from "./use-grid-table";

const ARROWS: Record<string, Direction> = {
  ArrowUp: "up",
  ArrowDown: "down",
  ArrowLeft: "left",
  ArrowRight: "right",
};

function Value({ column, value }: { column: SheetColumn; value: string }) {
  const href = cellHref(column.type, value);
  if (href) {
    // Only the icon is the link (Clay's): the text stays the cell's own,
    // so a press selects it and a double-click edits it, as on any cell.
    const external = cellLinkIsExternal(column.type);
    const Icon = external ? SquareArrowOutUpRight : Mail;
    const linkVerb = external ? "Open" : "Email";
    return (
      <span className="flex min-w-0 items-center gap-1.5">
        <a
          href={href}
          {...(cellLinkIsExternal(column.type) ? { target: "_blank", rel: "noreferrer" } : {})}
          aria-label={`${linkVerb} ${value}`}
          title={`${linkVerb} ${value}`}
          className="flex-none rounded text-faint hover:text-signal focus-visible:ring-2 focus-visible:ring-signal"
        >
          <Icon aria-hidden className="h-3.5 w-3.5" />
        </a>
        <span className="truncate text-muted underline decoration-hairline underline-offset-2">{value}</span>
      </span>
    );
  }
  const moment = cellMoment(column.type, value);
  if (moment) {
    return <LocalTime iso={moment} format={TIME_FORMAT.STAMP} className="truncate text-foreground" title={moment} />;
  }
  const number = cellNumber(column.type, value);
  if (number) return <span className="truncate text-foreground tabular-nums">{number}</span>;
  return <span className="truncate text-foreground">{value}</span>;
}

/** One cell of one row: a fixed box the column's width, its content
 * on one line and clipped at the edge. What it holds depends on the
 * column's kind. A webhook column holds no value, so its cell is its
 * state off the row's ledger. An AI cell renders its state only while
 * it has no value: a REAL VALUE always outranks a state, with a mark
 * beside it when the row's run had a degraded tool. Both come off
 * THIS row object, so a value and its state can never come from
 * different requests and disagree. A plain cell is the value (a
 * checkbox's box), or nothing. The cell is focusable so the popovers inside (a state's
 * cause, the degraded mark) have a keyboard path to them, and so the
 * copy and paste keys land on it: the same verbs the right-click menu
 * offers, bound here when the grid can write. The ring shows on any
 * focus, a click's included (the sheet's cell cursor), not only the
 * keyboard's. The marks on the
 * element are how that menu learns which cell was pressed. On a grid
 * that can write, a cell is also where typing lands: a printable key
 * opens the cell's editor with that character (typing replaces),
 * Enter, F2 or a double-click opens it on the value. An AI cell opens
 * no editor: its answer is edited in its details, beside its reason, so
 * Enter opens them (focus moving in), F2 opens their edit on what the
 * cell shows and a printable key on that key. A cell no person writes
 * opens its details to read on Enter or a double-click. Delete or
 * Backspace clears it when it is `clearable`, the arrows move between
 * cells and Tab between editable ones. A checkbox cell opens no
 * editor: its box or Enter toggles it. Shift+click and Shift+arrows
 * stretch a range from the focused cell; inside one, Cmd+C, Cmd+V,
 * Delete and Backspace act on the range and Escape drops it. */
export function GridCell({
  column,
  row,
  width,
  searchProvider,
}: {
  column: SheetColumn;
  row: RenderableSheetRow;
  width: CellWidth;
  searchProvider: SearchProviderChoice;
}) {
  const actions = useCellActions();
  const editing = useCellEditing();
  const range = useCellRange();
  // Whether this cell's last press stretched a range, for its click.
  const stretchedRef = useRef(false);
  const inRange = range?.has(row.id, column.key) ?? false;
  const value = row.data[column.key] ?? "";
  const entry = column.kind === "ai" ? row.states?.[column.key] : undefined;
  const state = !value ? entry : undefined;
  const isEditing = editing?.editing?.rowId === row.id && editing.editing.columnKey === column.key;
  const editable = editing !== null && isEditable(column);
  const box = useCheckboxToggle(row.id, column, value);
  // The one answer to "is the box drawn": the render picks the box by it
  // and Enter toggles only by it, so a key never writes to a cell whose
  // screen shows a state or an unconfirmed answer instead.
  const showingBox = !isEditing && state === undefined && showsBox(column, value);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    // Only the cell itself: a key pressed inside a popover's textarea
    // or on a link within the cell is that element's to handle.
    if (!actions || event.target !== event.currentTarget) return;
    if (event.metaKey || event.ctrlKey) {
      // The plain chord only: Shift or Alt makes another shortcut (or
      // the browser's), and the letter is read case-blind so Caps
      // Lock does not defeat it.
      if (event.shiftKey || event.altKey) return;
      const key = event.key.toLowerCase();
      // A range copies as one, whatever the focused cell holds.
      if (key === "c" && range?.active && inRange) {
        event.preventDefault();
        range.copy();
        return;
      }
      // A range takes a paste at its corner, whatever the focused cell is.
      if (!acceptsPaste(column) && !(key === "v" && range?.active && inRange)) return;
      if (key === "c") {
        event.preventDefault();
        actions.copy(row.id, column.key);
      } else if (key === "v") {
        event.preventDefault();
        actions.paste(row.id, column.key);
      }
      return;
    }
    const direction = ARROWS[event.key];
    if (direction) {
      // Every column, a webhook's cell included; at an edge the browser
      // keeps the key (the scroll region moves). Alt chords are the
      // browser's (back, forward); Shift stretches a cell range.
      if (event.altKey) return;
      if (event.shiftKey) {
        // Stretches the range a step; focus stays on its anchor.
        if (!range) return;
        event.preventDefault();
        range.extendBy({ rowId: row.id, columnKey: column.key }, direction);
        return;
      }
      range?.collapse();
      if (actions.focusNeighbour(row.id, column.key, direction)) event.preventDefault();
      return;
    }
    if (range?.active && event.key === "Escape") {
      event.preventDefault();
      range.collapse();
      return;
    }
    if (range?.active && inRange && (event.key === "Delete" || event.key === "Backspace")) {
      // Every cell in it a single clear would, whatever the focused one is.
      event.preventDefault();
      if (!event.repeat) range.clear();
      return;
    }
    if (event.key === "Tab" && editable) {
      // Over the editable cells; falls through to the page's order at
      // the row's edge.
      const moved = actions.focusNeighbour(row.id, column.key, event.shiftKey ? "left" : "right", "editable");
      if (moved) event.preventDefault();
      return;
    }
    if (event.key === "Escape" && actions.closeDetails()) {
      event.preventDefault();
      return;
    }
    if (opensDetails(event) && hasDetails(column)) {
      event.preventDefault();
      actions.openDetails(row.id, column.key);
      return;
    }
    // Where the grid opens no editor, Enter opens the cell to read: an
    // AI cell (edited in its details, beside its reason) and a cell no
    // person writes. A box a person can toggle keeps Enter as its toggle.
    const toggles = showingBox && editable;
    if (event.key === "Enter" && !toggles && hasDetails(column) && (column.kind === "ai" || !editable)) {
      event.preventDefault();
      actions.openDetails(row.id, column.key, true);
      return;
    }
    if (!editable || event.altKey) return;
    if (event.key === "Delete" || event.key === "Backspace") {
      // Clears without opening the editor, as a spreadsheet does. A
      // held key repeats: one clear per press.
      event.preventDefault();
      if (!event.repeat && clearable(column, row)) void actions.clear(row.id, column.key);
      return;
    }
    if (isCheckbox(column)) {
      // No text to type: Enter toggles a drawn box, and nothing opens an
      // editor.
      if (event.key === "Enter" && !event.repeat && showingBox) {
        event.preventDefault();
        box.toggle?.();
      }
      return;
    }
    if (column.kind === "ai") {
      // An answer is edited in its details, beside its reason: F2 opens
      // the box on what the cell shows, a printable key on that key
      // (typing replaces, as in the grid).
      const shown = value || unconfirmedAnswer(column, row);
      const text = event.key === "F2" ? shown : event.key.length === 1 ? event.key : null;
      if (text === null) return;
      event.preventDefault();
      actions.editDetails(row.id, column.key, { from: cellVersion(row, column.key), text });
      return;
    }
    if (event.key === "Enter" || event.key === "F2") {
      event.preventDefault();
      editing.start({ rowId: row.id, columnKey: column.key, initial: value });
    } else if (event.key.length === 1) {
      event.preventDefault();
      editing.start({ rowId: row.id, columnKey: column.key, initial: event.key });
    }
  }

  // A right-click focuses the cell too, so the one the menu opened on
  // wears the ring; a left click focuses it by default.
  // A press on a link or a mark inside the cell is theirs; a press on
  // the value's own text is the cell's, as a press on its padding is.
  function pressOwnedInside(target: EventTarget | null): boolean {
    return (target as Element | null)?.closest("a, button, [role=button], [role=checkbox]") !== null;
  }

  function onPointerDown(event: PointerEvent<HTMLDivElement>) {
    // Inside a range, focus stays on its anchor: the menu acts on the range.
    if (event.button === 2 && !inRange && !pressOwnedInside(event.target)) event.currentTarget.focus({ preventScroll: true });
  }

  // Shift+press stretches a range from the focused cell to this one.
  // Taken on mousedown: preventing it keeps focus on the anchor and
  // stops the browser selecting the text in between.
  function onMouseDown(event: MouseEvent<HTMLDivElement>) {
    // A menu press inside a range (a right press, or Ctrl+press, a Mac's
    // right click) leaves focus on its anchor: focus landing here would
    // drop the range before its menu opens.
    const menuPress = event.button === 2 || (event.button === 0 && event.ctrlKey);
    if (menuPress && inRange) {
      event.preventDefault();
      return;
    }
    stretchedRef.current = false;
    if (event.button !== 0 || !event.shiftKey || !range || isEditing || pressOwnedInside(event.target)) return;
    if (!range.extendTo({ rowId: row.id, columnKey: column.key })) return;
    stretchedRef.current = true;
    event.preventDefault();
  }

  function onClick(event: MouseEvent<HTMLDivElement>) {
    // React bubbles a portal's clicks (a cause's popover) through the
    // cell, so a press outside the cell's own DOM is not the cell's;
    // nor is one on a link or mark inside it, nor the editor's.
    if (isEditing || !event.currentTarget.contains(event.target as Node) || pressOwnedInside(event.target)) return;
    // A Ctrl+press inside a range was its menu's (see onMouseDown).
    if (event.ctrlKey && inRange) return;
    // A Shift+press that stretched a range is the range's; it neither
    // selects the cell nor drops the range. One with no cell to stretch
    // from is a plain press.
    if (event.shiftKey && stretchedRef.current) return;
    range?.collapse();
    actions?.select(row.id, column.key, SELECT_HOW.PRESS);
  }

  function onDoubleClick(event: MouseEvent<HTMLDivElement>) {
    if (isEditing || column.kind === "ai" || isCheckbox(column) || pressOwnedInside(event.target)) return;
    // A cell no person writes has nothing to edit: it opens to read.
    if (!editable) {
      if (actions && hasDetails(column)) actions.openDetails(row.id, column.key);
      return;
    }
    editing.start({ rowId: row.id, columnKey: column.key, initial: value });
  }

  return (
    <div
      tabIndex={0}
      data-row-id={row.id}
      data-column-key={column.key}
      onKeyDown={onKeyDown}
      onPointerDown={onPointerDown}
      onMouseDown={onMouseDown}
      onClick={onClick}
      onDoubleClick={onDoubleClick}
      className={cn(
        "relative flex h-full min-w-0 flex-none items-center gap-2 border-b border-r border-hairline p-2 text-sm tabular-nums outline-none focus:ring-2 focus:ring-inset focus:ring-signal",
        // The row selection's wash, a step deeper: a range reads as
        // picked cells, not picked rows.
        inRange && "bg-signal/10",
      )}
      style={{ width }}
    >
      {isEditing ? (
        <CellEditor
          rowId={row.id}
          columnKey={column.key}
          initial={editing.editing!.initial}
          current={value}
          clearable={clearable(column, row)}
          version={cellVersion(row, column.key)}
          type={column.type}
        />
      ) : column.kind === "webhook" ? (
        <WebhookCellState entry={row.states?.[column.key]} />
      ) : state?.state === "unverified" && state.unconfirmed ? (
        <UnconfirmedAnswer rowId={row.id} column={column} value={state.unconfirmed} />
      ) : state !== undefined ? (
        <AiCellState entry={state} searchProvider={searchProvider} />
      ) : (
        <>
          {showingBox ? (
            <CheckboxValue column={column} toggle={box} />
          ) : (
            value && <Value column={column} value={value} />
          )}
          {isDegradedFill(entry) && <DegradedToolMark tools={entry.tools} searchProvider={searchProvider} />}
        </>
      )}
    </div>
  );
}
