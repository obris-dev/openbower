"use client";

import type { ColumnType } from "@bower/api";
import { cn, IconButton } from "@bower/ui";
import { Maximize2 } from "lucide-react";

import { useEffect, useLayoutEffect, useRef, useState, type FocusEvent, type KeyboardEvent } from "react";

import { useCellActions } from "./cell-actions";
import { asTyped, takesLines } from "../../../../_components/cell-lines";
import { EDIT_IN_DETAILS } from "../cell-details";
import { useCellEditing } from "./cell-editing";
import { placeEditor, type EditorPlacement } from "./lib/editor-placement";

/** The cell's own editor: a box over the cell, at least its width and
 * growing to the draft's height, so a long value reads whole. Mounted
 * when the cell starts editing (so autoFocus lands), holding the draft.
 * Enter commits and leaves focus on the cell; Shift+Enter is a new line
 * where the type takes one (text); its expand icon moves the draft,
 * unsaved, to the cell's details; Escape closes with nothing written;
 * Tab commits and moves to the next editable cell (Shift+Tab the
 * previous); clicking away commits. A blank draft CLEARS the cell
 * when the cell is `clearable`, and
 * on one being filled closes with nothing written; a draft equal to
 * the value is no write. A refusal on Enter keeps the editor
 * open with the draft, the sheet's toast saying why, so the value
 * can be fixed in place; a refusal on the way out closes it, and the
 * cell keeps what it had. An editor that is unmounted without a word
 * (its row scrolled out of the virtual window) settles itself: React
 * delivers no blur to an unmounting input, so the draft is committed
 * from the cleanup, unless it is blank (a clear takes a gesture: Enter,
 * Tab or clicking away). Every close names this cell, so a close that
 * arrives late (a write answering after another cell opened) leaves
 * that cell's editor alone. */
export function CellEditor({
  rowId,
  columnKey,
  initial,
  current,
  clearable,
  version,
  type,
}: {
  rowId: string;
  columnKey: string;
  initial: string;
  current: string;
  /** Whether a blank draft may clear the cell (`clearable`, read off
   * the cell as the editor renders). */
  clearable: boolean;
  /** The cell's version (`cellVersion`), which a draft handed to the
   * details lives against. */
  version: string;
  /** The column's type: one that takes no new lines reads Shift+Enter
   * as Enter and a pasted block as one line. */
  type: ColumnType;
}) {
  const actions = useCellActions();
  const editing = useCellEditing();
  const [draft, setDraft] = useState(initial);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const [place, setPlace] = useState<EditorPlacement | null>(null);
  // Measured before the first paint: the grid clips what overflows it,
  // and the sticky bands and gutter cover its top and left.
  useLayoutEffect(() => {
    const cell = boxRef.current?.parentElement;
    const grid = cell?.closest("[data-grid-id]");
    if (!cell || !grid) return;
    const bounds = grid.getBoundingClientRect();
    const bands = [...grid.querySelectorAll("[data-sticky-top]")].map((band) => band.getBoundingClientRect().bottom);
    const gutter = cell.parentElement?.firstElementChild?.getBoundingClientRect().right ?? bounds.left;
    const area = { top: Math.max(bounds.top, ...bands), bottom: bounds.bottom, left: gutter, right: bounds.right };
    setPlace(placeEditor(cell.getBoundingClientRect(), area));
  }, []);
  // Settled once: a close moves focus, which blurs, which must not
  // commit a second time; a commit in flight must not start another.
  const settledRef = useRef(false);
  const busyRef = useRef(false);
  // The live draft, for the unmount cleanup (a closure from mount);
  // written where the draft changes, never during render.
  const draftRef = useRef(initial);

  function settle(refocus: boolean) {
    if (settledRef.current) return;
    settledRef.current = true;
    if (refocus) {
      const cell = inputRef.current?.closest<HTMLElement>("[data-row-id][tabindex]");
      cell?.focus({ preventScroll: true });
    }
    editing?.done({ rowId, columnKey });
  }

  // Mount-only on purpose: the refs carry the live draft, and the
  // value opened against is the one to compare with. The settling is
  // deferred a tick: in development React runs this cleanup and then
  // the effect again on the same instance (a simulated unmount), and
  // the re-run cancels the pending settle; a real unmount lets it run.
  const pendingSettleRef = useRef<number | null>(null);
  useEffect(() => {
    if (pendingSettleRef.current !== null) {
      window.clearTimeout(pendingSettleRef.current);
      pendingSettleRef.current = null;
    }
    return () => {
      pendingSettleRef.current = window.setTimeout(() => {
        pendingSettleRef.current = null;
        if (settledRef.current) return;
        settledRef.current = true;
        // Never a clear: the person made no gesture (the row scrolled
        // away), and emptying a cell is one.
        const value = draftRef.current.trim();
        if (value !== "" && value !== current.trim() && actions) void actions.write(rowId, columnKey, draftRef.current);
        editing?.done({ rowId, columnKey });
      }, 0);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function commit(): Promise<boolean> {
    if (settledRef.current || busyRef.current || !actions) return false;
    if (draft.trim() === current.trim()) return true;
    const blank = draft.trim() === "";
    // A cell that cannot be cleared (being filled) keeps its value: the
    // editor closes with nothing written.
    if (blank && !clearable) return true;
    busyRef.current = true;
    const outcome = blank ? await actions.clear(rowId, columnKey) : await actions.write(rowId, columnKey, draft);
    busyRef.current = false;
    return outcome.ok;
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    // A key that belongs to an open composition (a CJK input method
    // picking a candidate) is not the editor's: Enter takes the
    // candidate, Escape drops it. Safari reports the key as 229.
    if (event.nativeEvent.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter" && (!event.shiftKey || !takesLines(type))) {
      event.preventDefault();
      void commit().then((ok) => {
        if (ok) settle(true);
      });
    } else if (event.key === "Escape") {
      event.preventDefault();
      settle(true);
    } else if (event.key === "Tab") {
      event.preventDefault();
      const direction = event.shiftKey ? "left" : "right";
      void commit().then((ok) => {
        if (!ok) return;
        settle(true);
        actions?.focusNeighbour(rowId, columnKey, direction, "editable");
      });
    }
  }

  function onBlur(_event: FocusEvent<HTMLTextAreaElement>) {
    if (settledRef.current) return;
    void commit().then(() => settle(false));
  }

  function expand() {
    // The draft moves to the details' box unsaved, where focus lands;
    // nothing is written until it is saved there.
    if (settledRef.current || busyRef.current || !actions) return;
    actions.editDetails(rowId, columnKey, { from: version, text: draft });
    settle(false);
  }

  return (
    // Floats over the rows around it, at least the column's width, so
    // the whole value reads while it is edited.
    <div
      ref={boxRef}
      className={cn(
        "absolute z-20 rounded-sm bg-surface shadow-lg ring-2 ring-inset ring-signal",
        place?.up ? "bottom-0" : "top-0",
        place?.leftward ? "right-0" : "left-0",
        place === null && "invisible",
      )}
      style={{ width: place?.width }}
    >
      <textarea
        ref={inputRef}
        autoFocus
        aria-label="Cell value"
        value={draft}
        onChange={(event) => {
          const text = asTyped(type, event.target.value);
          draftRef.current = text;
          setDraft(text);
        }}
        onKeyDown={onKeyDown}
        onBlur={onBlur}
        onFocus={(event) => {
          const end = event.currentTarget.value.length;
          event.currentTarget.setSelectionRange(end, end);
        }}
        style={{ maxHeight: place?.maxHeight }}
        className="block min-h-9 w-full resize-none bg-transparent p-2 pr-9 text-sm text-foreground tabular-nums outline-none [field-sizing:content]"
      />
      <IconButton
        label={EDIT_IN_DETAILS}
        icon={Maximize2}
        // Keeps the textarea's focus: a blur would commit and close
        // before the click lands.
        onPointerDown={(event) => event.preventDefault()}
        onClick={expand}
        tabIndex={-1}
        className="absolute right-1 top-1 bg-surface"
      />
    </div>
  );
}
