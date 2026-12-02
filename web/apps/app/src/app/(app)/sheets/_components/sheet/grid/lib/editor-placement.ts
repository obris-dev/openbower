/** The cell editor's box at its fullest: tall enough to read a long
 * value, as wide as a reading measure. */
export const EDITOR_MAX_HEIGHT = 288;
export const EDITOR_WIDTH = 384;

type Edges = { top: number; bottom: number; left: number; right: number };

export type EditorPlacement = {
  /** Grows upward from the cell's bottom edge, not down from its top. */
  up: boolean;
  /** Reaches leftward from the cell's right edge, not right from its left. */
  leftward: boolean;
  maxHeight: number;
  width: number;
};

/** Where the editor's box fits inside the grid, which clips whatever
 * overflows it: down and right from the cell where there is room, else
 * the way with more, capped by that room. `area` is the grid's edges
 * less what covers them (the sticky bands above, the gutter at left). */
export function placeEditor(cell: Edges, area: Edges): EditorPlacement {
  const below = area.bottom - cell.top;
  const above = cell.bottom - area.top;
  const up = below < EDITOR_MAX_HEIGHT && above > below;
  const right = area.right - cell.left;
  const left = cell.right - area.left;
  const leftward = right < EDITOR_WIDTH && left > right;
  const cellWidth = cell.right - cell.left;
  const room = leftward ? left : right;
  return {
    up,
    leftward,
    maxHeight: Math.min(EDITOR_MAX_HEIGHT, up ? above : below),
    width: Math.max(cellWidth, Math.min(EDITOR_WIDTH, room)),
  };
}
