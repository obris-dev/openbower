"use client";

import type { SheetColumn } from "@bower/api";
import { Checkbox } from "@bower/ui";

import { useState } from "react";

import { useCellActions } from "./cell-actions";
import { useCellEditing } from "./cell-editing";
import { isChecked } from "../../../../_components/cell-checkbox";
import { toggled } from "./lib/cell-checkbox";
import { isEditable } from "./lib/cell-navigation";

export type CheckboxToggle = {
  /** The value the box shows: the one being written while its write is
   * out, so a click reads at once. */
  shown: string;
  /** null on a grid that cannot write, or a column no person sets. */
  toggle: (() => void) | null;
};

/** A checkbox cell's toggle, shared by the box's click and the cell's
 * Enter. One write at a time: a second press while the first is out
 * would toggle from the value the server has not answered yet. */
export function useCheckboxToggle(rowId: string, column: SheetColumn, value: string): CheckboxToggle {
  const actions = useCellActions();
  const editing = useCellEditing();
  const [writing, setWriting] = useState<string | null>(null);
  if (!actions || !editing || !isEditable(column)) return { shown: value, toggle: null };
  const write = actions.toggle;
  function toggle() {
    if (writing !== null) return;
    const next = toggled(value);
    setWriting(next);
    void (async () => {
      // A refusal is toasted by the write; either way, a throw included,
      // the box goes back to reading the row, which holds whatever the
      // server kept. A box left on its optimistic value would also stay
      // locked, since a toggle waits for the one before it.
      try {
        await write(rowId, column.key, next);
      } finally {
        setWriting(null);
      }
    })();
  }
  return { shown: writing ?? value, toggle };
}

export function CheckboxValue({ column, toggle }: { column: SheetColumn; toggle: CheckboxToggle }) {
  return (
    <Checkbox
      checked={isChecked(toggle.shown)}
      onChange={() => toggle.toggle?.()}
      disabled={toggle.toggle === null}
      // The cell is the keyboard's stop (Enter toggles); a second stop
      // inside every checkbox cell would double Tab's path.
      tabIndex={-1}
      aria-label={column.label}
    />
  );
}
