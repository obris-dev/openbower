"use client";

import { useCallback, useRef, type RefObject } from "react";
import { defaultRangeExtractor, useVirtualizer, type Range, type VirtualItem } from "@tanstack/react-virtual";

import { ROW_HEIGHT } from "./lib/column-sizing";

// Rows painted past each edge of the viewport, so a flick does not
// reach a blank band before the next render lands. Binary.
const OVERSCAN_ROWS = 12;

/** Which rows are on screen, and where each one sits, over the
 * sheet's own scroll region. Every row is ROW_HEIGHT tall by
 * construction (the row component paints the same constant), so the
 * estimate is exact and nothing is measured. The body does not start
 * at the top of the scroll region (the header band and the tracker
 * row come first), so the body's own offset is the virtualizer's
 * margin and a row positions by its start minus that margin. The
 * ONE place the grid knows its virtualizer library. `keep` names a row
 * painted wherever the scroll is (the focused cell's): unpainted, it
 * would take focus with it, and with focus every key the grid answers.
 * It is asked when the window is worked out (a scroll), never held as
 * state, so a focus move re-renders nothing: a newly focused row is
 * already painted. */
export function useVirtualRows(
  count: number,
  scrollRef: RefObject<HTMLDivElement | null>,
  keep: () => number,
): {
  bodyRef: RefObject<HTMLDivElement | null>;
  items: VirtualItem[];
  totalSize: number;
  scrollMargin: number;
} {
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const rangeExtractor = useCallback(
    (range: Range) => {
      const painted = defaultRangeExtractor(range);
      const row = keep();
      if (row < 0 || row >= count || painted.includes(row)) return painted;
      return [...painted, row].sort((a, b) => a - b);
    },
    [keep, count],
  );
  const virtualizer = useVirtualizer({
    rangeExtractor,
    count,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: OVERSCAN_ROWS,
    scrollMargin: bodyRef.current?.offsetTop ?? 0,
  });
  return {
    bodyRef,
    items: virtualizer.getVirtualItems(),
    totalSize: virtualizer.getTotalSize(),
    scrollMargin: virtualizer.options.scrollMargin,
  };
}
