import type { SheetColumn } from "@bower/api";

// The ONE home for a checkbox cell's stored values and how one reads
// where no box is drawn (the details panel, an unconfirmed answer, an
// agent's test run): display only, so copy, export and every sender
// keep the stored word.

/** The two values the contract's shape rule stores (_checkbox in
 * openbower_schema/cell_types.py). Blank is neither: a cell nothing
 * has answered. */
export const CHECKBOX = { CHECKED: "true", UNCHECKED: "false" } as const;

const SHOWN: Readonly<Record<string, string>> = { [CHECKBOX.CHECKED]: "Yes", [CHECKBOX.UNCHECKED]: "No" };

export function isCheckbox(column: Pick<SheetColumn, "type">): boolean {
  return column.type === "checkbox";
}

export function isChecked(value: string): boolean {
  return value === CHECKBOX.CHECKED;
}

/** Yes or No for a checkbox's stored value, or null when the value
 * renders as stored (another type, or a value the rule would refuse). */
export function cellCheckbox(type: string, value: string): string | null {
  if (type !== "checkbox") return null;
  return SHOWN[value] ?? null;
}
