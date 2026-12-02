"use client";

import { useEffect, useId, useRef, useState } from "react";

import { Button, cn, CopyButton, IconButton, LocalTime, Skeleton, Textarea, TIME_FORMAT, TouchTarget } from "@bower/ui";
import { Pencil, X } from "lucide-react";
import type { ApiResult, CellDetail, RenderableSheetRow, SheetColumn } from "@bower/api";

import { redirectIfUnauthenticated } from "@/lib/ensure-ok";

import { cellCheckbox } from "../../../../_components/cell-checkbox";
import { cellHref, cellLinkIsExternal } from "../../../../_components/cell-link";
import { cellMoment } from "../../../../_components/cell-moment";
import { cellNumber } from "../../../../_components/cell-number";
import { cellCauseSentence, type SearchProviderChoice } from "../fill";
import type { RowOutcome } from "../use-rows";
import { ConfidenceMark } from "./confidence-mark";
import {
  DETAIL_FAILED,
  EDIT_ANSWER,
  EMPTY_CELL,
  NOT_ON_SHEET,
  UNCONFIRMED_LABEL,
  USE_ANSWER,
  YOU_SET_THIS,
} from "./lib/confidence";
import { cellVersion, detailsView, isFixing, type AnswerFix } from "./lib/details-view";

export type DetailsTarget = { row: RenderableSheetRow; column: SheetColumn };

type Loaded = { status: "loading" } | { status: "ready"; detail: CellDetail } | { status: "failed" };

// A held arrow key passes cells faster than this, so only the cell it
// stops on is read.
const DETAIL_SETTLE_MS = 150;

/** The place to read one cell in full, docked beside the grid (Clay's
 * cell details): NOT a modal, so the sheet stays live beside it and the
 * next cell is one press away. The grid keeps every row to one line; a
 * long value, or why an agent answered what it did, is read here. Any
 * plain or AI cell: the whole value (wrapped, selectable, copyable);
 * for an agent's cell, how sure its run was and its full reasoning in
 * the open (the body scrolls), read when the cell is opened; for an
 * unconfirmed answer, Use answer or a fix of it first (the pencil),
 * the person's own write. Below sm it
 * covers the sheet, which has no room for both. */
export function CellDetailsPanel({
  target,
  columns,
  searchProvider,
  onClose,
  detail,
  write,
  fix,
  onFix,
}: {
  target: DetailsTarget;
  columns: SheetColumn[];
  searchProvider: SearchProviderChoice;
  onClose: () => void;
  detail: (rowId: string, columnKey: string) => Promise<ApiResult<CellDetail>>;
  write: (rowId: string, columnKey: string, value: string) => Promise<RowOutcome>;
  /** This cell's unsaved fix, held by the sheet so it outlives the panel. */
  fix: AnswerFix | undefined;
  onFix: (fix: AnswerFix | null) => void;
}) {
  const view = detailsView(columns, target.column, target.row);
  const unconfirmed = view.unconfirmed;
  const [using, setUsing] = useState(false);
  // Read synchronously: two presses inside one render both see `using`
  // as it was, so the guard cannot be the state.
  const busyRef = useRef(false);
  // Leaving the fix unmounts what held focus, so focus is handed on:
  // to the pencil after a cancel, to the panel after a save (the pencil
  // goes with the answer), back to the box after a refusal. Without it
  // focus falls to the page and Escape no longer closes the panel.
  const asideRef = useRef<HTMLElement>(null);
  const boxRef = useRef<HTMLTextAreaElement>(null);
  const [backToPencil, setBackToPencil] = useState(false);
  const boxId = useId();
  const fixing = isFixing(fix, unconfirmed) ? fix : null;
  const setDraft = (text: string | null) => onFix(text === null ? null : { from: unconfirmed, text });
  function cancelFix() {
    setBackToPencil(true);
    setDraft(null);
  }

  async function use(value: string) {
    // One write at a time: a held Cmd+Enter would send the fix twice.
    if (busyRef.current) return;
    busyRef.current = true;
    setUsing(true);
    const outcome = await write(target.row.id, target.column.key, value);
    // On success the row swaps in with the value and the footer goes;
    // on a refusal the sheet's toast says why and the answer (or the
    // fix) stays.
    busyRef.current = false;
    setUsing(false);
    if (!outcome.ok) {
      boxRef.current?.focus();
      return;
    }
    onFix(null);
    asideRef.current?.focus();
  }

  return (
    <aside
      ref={asideRef}
      tabIndex={-1}
      aria-label={`${target.column.label} details`}
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          event.stopPropagation();
          onClose();
        }
      }}
      className="flex min-h-0 w-full flex-col outline-none border-l border-hairline bg-surface max-sm:absolute max-sm:inset-0 max-sm:z-30 sm:w-96 sm:flex-none"
    >
      <div className="flex h-12 shrink-0 items-center justify-between gap-2 border-b border-hairline px-4">
        <h2 className="min-w-0 truncate text-sm font-semibold text-foreground">{target.column.label}</h2>
        <button
          type="button"
          onClick={onClose}
          className="relative shrink-0 rounded-md p-1.5 text-faint transition-colors hover:bg-wash hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-signal-600"
        >
          <TouchTarget>
            <span className="sr-only">Close</span>
            <X aria-hidden className="h-4 w-4" />
          </TouchTarget>
        </button>
      </div>
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4 text-sm">
        {view.rowLabel && <p className="-mt-1 text-faint">{view.rowLabel}</p>}
        {!fixing ? (
          <CellValue
            column={target.column}
            value={view.value}
            unconfirmed={unconfirmed}
            onEdit={view.fixable && !using ? () => setDraft(unconfirmed) : null}
            focusEdit={backToPencil}
          />
        ) : (
          <div>
            {/* The reading view's caption, kept: it names what is being fixed. */}
            <label htmlFor={boxId} className="mb-1 block text-xs text-faint">
              {UNCONFIRMED_LABEL}
            </label>
            <Textarea
              id={boxId}
              ref={boxRef}
              autoFocus
              // Grows to show the whole answer, up to half the screen;
              // resized only in height, so it never outgrows the panel.
              className="max-h-[50vh] min-h-24 resize-y [field-sizing:content]"
              value={fixing.text}
              // Typing during the save would be wiped when it lands.
              readOnly={using}
              // The caret at the end, as the grid's editor opens.
              onFocus={(event) => {
                const end = event.currentTarget.value.length;
                event.currentTarget.setSelectionRange(end, end);
              }}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                // Escape drops an IME candidate and Enter picks one: neither
                // is the fix's, nor the panel's, while a composition is open.
                if (event.nativeEvent.isComposing || event.keyCode === 229) {
                  event.stopPropagation();
                  return;
                }
                if (event.key === "Escape") {
                  // Escape leaves the edit, not the panel.
                  event.stopPropagation();
                  cancelFix();
                } else if (event.key === "Enter" && !event.shiftKey) {
                  // Enter saves, as the grid's editor does; Shift+Enter is a
                  // new line.
                  event.preventDefault();
                  if (fixing.text.trim()) void use(fixing.text);
                }
              }}
            />
          </div>
        )}
        {view.agent && (
          <AgentAccount
            rowId={target.row.id}
            columnKey={target.column.key}
            version={cellVersion(target.row, target.column.key)}
            cause={target.row.states?.[target.column.key] ? cellCauseSentence(target.row.states[target.column.key]!, searchProvider) : null}
            filled={Boolean(view.value)}
            detail={detail}
          />
        )}
      </div>
      {unconfirmed && !fixing && (
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-hairline px-4 py-3">
          <p className="text-sm text-faint">{NOT_ON_SHEET}</p>
          <Button variant="secondary" size="sm" loading={using} onClick={() => void use(unconfirmed)}>
            {USE_ANSWER}
          </Button>
        </div>
      )}
      {fixing && (
        // The reading footer's shape, so the swap moves only its buttons.
        <div className="flex shrink-0 items-center justify-between gap-3 border-t border-hairline px-4 py-3">
          <p className="text-sm text-faint">{NOT_ON_SHEET}</p>
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" disabled={using} onClick={cancelFix}>
              Cancel
            </Button>
            <Button size="sm" loading={using} disabled={!fixing.text.trim()} onClick={() => void use(fixing.text)}>
              Save
            </Button>
          </div>
        </div>
      )}
    </aside>
  );
}

/** The value in full. A URL is a link, an unconfirmed one included:
 * opening it is how a person checks the answer before using it. A
 * moment reads in the reader's zone, an amount with grouped digits, a
 * checkbox as Yes or No; the copy is the stored value either way. */
function CellValue({
  column,
  value,
  unconfirmed,
  onEdit,
  focusEdit,
}: {
  column: SheetColumn;
  value: string;
  unconfirmed: string;
  /** null where the answer has nothing to fix (a checkbox, a set value). */
  onEdit: (() => void) | null;
  /** Mount the pencil focused: a fix was just left. */
  focusEdit: boolean;
}) {
  const shown = value || unconfirmed;
  if (!shown) return <p className="text-faint">{EMPTY_CELL}</p>;
  const href = cellHref(column.type, shown);
  const moment = cellMoment(column.type, shown);
  const number = cellNumber(column.type, shown);
  const checkbox = cellCheckbox(column.type, shown);
  return (
    <div className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        {unconfirmed && <p className="mb-1 text-xs text-faint">{UNCONFIRMED_LABEL}</p>}
        {href ? (
          <a
            href={href}
            {...(cellLinkIsExternal(column.type) ? { target: "_blank", rel: "noreferrer" } : {})}
            className={cn(
              "underline decoration-hairline underline-offset-2 hover:text-signal hover:decoration-current [overflow-wrap:anywhere]",
              unconfirmed ? "text-muted" : "text-foreground",
            )}
          >
            {shown}
          </a>
        ) : moment ? (
          <LocalTime iso={moment} format={TIME_FORMAT.STAMP} className="text-foreground" title={moment} />
        ) : (
          <p
            className={cn(
              "whitespace-pre-wrap [overflow-wrap:anywhere]",
              number && "tabular-nums",
              unconfirmed ? "text-muted" : "text-foreground",
            )}
          >
            {number ?? checkbox ?? shown}
          </p>
        )}
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {onEdit && <IconButton label={EDIT_ANSWER} icon={Pencil} autoFocus={focusEdit} onClick={onEdit} />}
        <CopyButton value={shown} label="Copy value" iconOnly />
      </div>
    </div>
  );
}

/** What the cell's record says about it, loaded on open: how sure the
 * model was and its full reasoning (the panel's body scrolls), or the
 * blank's cause when it answered nothing. */
function AgentAccount({
  rowId,
  columnKey,
  version,
  cause,
  filled,
  detail,
}: {
  rowId: string;
  columnKey: string;
  /** What the cell holds: a change (a write, a landed run) re-reads it. */
  version: string;
  cause: string | null;
  filled: boolean;
  detail: (rowId: string, columnKey: string) => Promise<ApiResult<CellDetail>>;
}) {
  const [loaded, setLoaded] = useState<Loaded>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    async function load() {
      const res = await detail(rowId, columnKey);
      if (cancelled || redirectIfUnauthenticated(res)) return;
      setLoaded(res.status === "ok" ? { status: "ready", detail: res.data } : { status: "failed" });
    }
    const timer = setTimeout(() => void load(), DETAIL_SETTLE_MS);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [detail, rowId, columnKey, version]);

  if (loaded.status === "loading") {
    return (
      <div className="space-y-2 border-t border-hairline pt-5">
        <Skeleton className="h-3 w-40" />
        <Skeleton className="h-3 w-72" />
        <Skeleton className="h-3 w-56" />
      </div>
    );
  }
  // A failed read still has the blank's cause, if any.
  if (loaded.status === "failed") {
    return cause ? <Account cause={cause} /> : filled ? null : <p className="border-t border-hairline pt-5 text-muted">{DETAIL_FAILED}</p>;
  }
  const { level, reason, state } = loaded.detail;
  if (!level && !reason) return state === "filled" && filled ? <Account cause={YOU_SET_THIS} /> : cause ? <Account cause={cause} /> : null;
  return (
    <div className="space-y-3 border-t border-hairline pt-5">
      {level && <ConfidenceMark level={level} />}
      {reason && <p className="whitespace-pre-wrap text-foreground [overflow-wrap:anywhere]">{reason}</p>}
    </div>
  );
}

function Account({ cause }: { cause: string }) {
  return <p className="border-t border-hairline pt-5 text-muted">{cause.endsWith(".") ? cause : `${cause}.`}</p>;
}
