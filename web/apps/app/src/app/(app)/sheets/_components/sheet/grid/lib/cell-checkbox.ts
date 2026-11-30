import type { SheetColumn } from "@bower/api";

import { CHECKBOX, isChecked } from "../../../../../_components/cell-checkbox.ts";
import { isEditable } from "./cell-navigation.ts";

export function isCheckbox(column: SheetColumn): boolean {
  return column.type === "checkbox";
}

/** What a toggle writes: a blank cell reads as unchecked, so its first
 * toggle checks it. */
export function toggled(value: string): string {
  return isChecked(value) ? CHECKBOX.UNCHECKED : CHECKBOX.CHECKED;
}

/** Whether a cell shows its box. Blank shows one only where a person
 * ticks it (unchecked until they do). Anywhere else blank means nothing
 * answered (an agent's cell, or an immutable column whose sender left
 * it out), so it shows no box and never reads as a "no". A value the
 * shape rule would refuse (rows added through the API keep one as sent)
 * shows as its text, as a number column's does, so a toggle never
 * overwrites what it cannot read. */
export function showsBox(column: SheetColumn, value: string): boolean {
  if (!isCheckbox(column)) return false;
  if (value === "") return column.kind === "plain" && isEditable(column);
  return value === CHECKBOX.CHECKED || value === CHECKBOX.UNCHECKED;
}
