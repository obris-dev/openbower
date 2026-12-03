"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ActionMenu,
  ActionMenuContent,
  ActionMenuItem,
  ActionMenuSeparator,
  ActionMenuSub,
  ActionMenuSubContent,
  ActionMenuSubTrigger,
  ActionMenuTrigger,
  Button,
  Input,
  useToast,
} from "@bower/ui";
import { MoreHorizontal, Pencil } from "lucide-react";
import { ANALYTICS_EVENT, track } from "@bower/analytics";
import {
  fetchCellDetail,
  deleteSheet,
  fetchAgentCatalog,
  fetchSignal,
  GENERIC_FAILURE,
  loginUrl, returnPath,
  postColumnFill,
  sheetVerbs,
  SHEET_KIND,
  type AgentConfig,
  type AiColumn,
  type SheetColumn,
  type WebhookColumn,
  webRoutes,
  type SignalDetail,
  type RenderableSheetRowsPage,
  type RowSelectionBody,
  type SheetDetail,
  type WebhookColumnBody,
  type WebhookColumnPatchBody,
} from "@bower/api";

import { ConfirmDelete } from "../../../_components/confirm-delete";
import { LinkButton } from "../../../../_components/link-button";
import { EDIT_SIGNAL_ACTION, ReconnectDialog, SignalBanner, SignalMarker } from "../../../_components/signals";
import { ensureOk, redirectIfUnauthenticated } from "@/lib/ensure-ok";
import { ADD_COLUMN_LABEL, AddColumnActionItems, type AddColumnKind } from "./add-column";
import { focusCell, isEditable, menuButtonId, SheetGrid, type WriteHow } from "./grid";
import { EditAiDrawer, UseAiDrawer, type AiColumnSubmission } from "./use-ai";
import { SendWebhookDrawer } from "./send-webhook";
import { AddRowsDrawer } from "./add-rows-drawer";
import { downloadSheetCsv } from "./export";
import { FillsGlance, needsSearchProvider, useFill, type SearchProviderChoice } from "./fill";
import { pendingRefreshDelayMs, pendingSignature, readsAreTroubled } from "./lib/pending-refresh";
import { useColumns, type ColumnOutcome } from "./use-columns";
import { notWrittenSentence } from "./lib/write-summary";
import { useRows, type RowsCellsOutcome, type RowWrite } from "./use-rows";
import { sinceFor, type Period } from "./lib/periods";
import { emptyPeriodNote, SignalBar, useLive, useLiveRefresh } from "./signal-bar";
import { useRowSelection } from "./use-row-selection";
import { SelectionBar } from "./selection-bar";
import { toBody } from "./lib/row-selection";
import { AddRowsBar } from "./add-rows-bar";
import { CellDetailsPanel, cellKey, useCellDetails } from "./cell-details";
import { AutofillControl } from "./autofill-control";

// The refusal toast's title names the act the person took.
// What a write did, as its toast says what it did not do.
const DONE: Record<WriteHow, string> = { paste: "pasted", typed: "saved", toggle: "changed", clear: "cleared" };
const NOTHING_SENT: RowsCellsOutcome = { ok: true, skipped: [], missing: [] };

const REFUSED_TITLE: Record<WriteHow, string> = {
  paste: "Paste refused",
  typed: "Edit refused",
  toggle: "Change refused",
  clear: "Clear refused",
};

/** The sheet, full-bleed under the shell's chrome in three bands, five
 * on a log: one slim toolbar (click-to-rename title left; the actions
 * right: Autofill, a log's Edit signal, then the menu, whose Add column
 * opens the column kinds), on a log its signal bar and banner, the grid as the
 * page's ONE scroll region (sticky header row,
 * an IntersectionObserver sentinel driving the keyset loadMore with
 * the button kept as fallback), and a sticky status footer (row count
 * left, the fills glance right: a passive high-level read so filling
 * or failed columns cannot hide off a wide sheet's edge; per-column
 * progress belongs to the tracker row under the header).
 * Three hooks own the three kinds of state (the summary and its
 * columns, the rows on screen, the fill attachment), and on a log the
 * signal it reads; this component composes their reactions to each
 * other and renders. */
export function Sheet({
  initialDetail,
  initialRows,
  period,
  initialLog,
}: {
  initialDetail: SheetDetail;
  initialRows: RenderableSheetRowsPage;
  /** A log's period; null on a standard sheet. */
  period: Period | null;
  /** A log's signal as the signals service had it at render; null on a
   * standard sheet, or when that read failed. */
  initialLog: SignalDetail | null;
}) {
  const router = useRouter();
  const toast = useToast();
  const columns = useColumns(initialDetail);
  const { detail, reread: rereadDetail } = columns;
  const verbs = sheetVerbs(detail);
  const { settingsHref } = verbs;
  const offersManagement = verbs.addRows || verbs.exportCsv || verbs.delete;
  const offersSheetMenu = verbs.addColumns || offersManagement;
  // What a log is comes off its kind; its period is only the window it
  // reads.
  const isLog = detail.kind === SHEET_KIND.LOG;
  // A log's rows read its period back from now, asked on every request.
  const sinceOf = useMemo(() => (period === null ? undefined : () => sinceFor(period, Date.now())), [period]);
  const {
    rows,
    hasMore,
    loadingMore,
    loadMore,
    refreshLoaded,
    setCells,
    setRowsCells,
    removeRow,
    removeRows,
    addRows: appendRows,
    scrollRef,
    sentinelRef,
  } = useRows(detail.id, initialRows, sinceOf);
  // A signal's own state, read again with its rows on a refresh or a Live
  // turn (a reconnect or a gone listener changes what the bar says).
  const [log, setLog] = useState(initialLog);
  const [askingReconnect, setAskingReconnect] = useState(false);
  const refreshButtonRef = useRef<HTMLButtonElement | null>(null);
  // The many-row writes in the order they were asked: each waits for the
  // one before it to answer, so a second Delete or Cmd+V never writes
  // over cells the first has not answered for, and none is dropped.
  const rowsWritesRef = useRef<Promise<unknown>>(Promise.resolve());
  const refreshSignal = useCallback(async (): Promise<boolean> => {
    // The sheet's own detail too: its row count gates the footer, select
    // all and Export CSV, and Live is how a signal's count moves.
    const [rowsRead, logRead] = await Promise.all([refreshLoaded(), fetchSignal(detail.id), rereadDetail()]);
    if (redirectIfUnauthenticated(logRead)) return false;
    if (logRead.status === "ok") setLog(logRead.data);
    // Answers for the rows, what the page's trouble line and a Refresh's
    // toast speak of; a signal the service did not answer keeps its last
    // read status.
    return rowsRead;
  }, [refreshLoaded, detail.id, rereadDetail]);
  // The one cell whose details are open, docked beside the grid. Read
  // off the live rows, so a Use answer or a poll shows in the panel.
  const details = useCellDetails(detail.columns);
  const detailsRow = details.open ? rows.find((row) => row.id === details.open!.rowId) : undefined;
  const detailsColumn = details.open ? detail.columns.find((column) => column.key === details.open!.columnKey) : undefined;
  const sheetId = detail.id;
  // Closing hands focus back to the cell the panel was on, so the
  // keyboard keeps its place in the grid.
  const closeDetails = useCallback(() => {
    const open = details.open;
    details.close();
    if (open) focusCell(document.querySelector(`[data-grid-id="${sheetId}"]`), open.rowId, open.columnKey);
  }, [details, sheetId]);
  const fetchDetail = useCallback(
    (rowId: string, columnKey: string) => fetchCellDetail(sheetId, rowId, columnKey),
    [sheetId],
  );
  // The rows a person has ticked: the sheet's, since the bar and its
  // confirm are rendered here.
  // On a log, a select all names the rows loaded from its period, so a
  // delete never reaches rows outside the period on screen.
  const selection = useRowSelection(rows, isLog ? rows.length : detail.row_count, {
    loadedOnly: isLog,
  });
  // The fill attachment polls the FILLS alone; cell states ride the
  // rows this component already holds.
  const fill = useFill(detail.id);

  // The title's draft while renaming; null = not renaming, so a draft
  // without a form is unrepresentable.
  const [titleDraft, setTitleDraft] = useState<string | null>(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [exporting, setExporting] = useState(false);
  // null = closed; the KIND arrives with the opening gesture (the
  // Add column menu), so half-open states are unrepresentable and the
  // two drawers (the AI column, the Send webhook column) can never be
  // open together.
  const [openDrawer, setOpenDrawer] = useState<
    { kind: "ai" } | { kind: "edit-ai"; column: AiColumn } | { kind: "webhook"; column: SheetColumn | null } | null
  >(null);
  const [addRowsOpen, setAddRowsOpen] = useState(false);

  // A cell whose row's run had a degraded web search composes the
  // deployment's search provider into its popover (the paid-provider nudge
  // belongs only to the free provider), fetched once and only when such a
  // cell is on screen: a sheet with none never pays for the catalog.
  // Absence degrades to the bare sentence.
  const [searchProvider, setSearchProviderChoice] = useState<SearchProviderChoice>(null);
  // The predicate lives with the nudge copy it serves (cell-state):
  // one spelling for the fetch gate and the renderer.
  const providerNeeded = rows.some((row) => Object.values(row.states ?? {}).some((entry) => needsSearchProvider(entry.tools)));
  useEffect(() => {
    if (!providerNeeded || searchProvider !== null) return;
    let superseded = false;
    async function load() {
      const res = await fetchAgentCatalog();
      if (!superseded && res.status === "ok") setSearchProviderChoice(res.data.search_provider);
    }
    void load();
    return () => {
      superseded = true;
    };
  }, [providerNeeded, searchProvider]);

  // Rows re-read when live work progressed (a run's attempted or a
  // column's filled or in-progress count moved), on first sight of it,
  // and once on the last-live-to-quiet edge, so cells written between
  // polls land in that final read. Live work is a live fill run OR a
  // column with rows in progress from any lane (an autofill has no
  // run). Terminal history on mount triggers nothing: the server
  // rendered those rows fresh.
  const runsSignature = [
    ...fill.runs.map((run) => `${run.id}:${run.counters.attempted}`),
    ...fill.summaries.map(
      (summary) =>
        `${summary.column_key}:${summary.current_fill_id}:${summary.current_status}:${summary.filled}:${summary.pending}`,
    ),
  ].join(" ");
  const anyLive = fill.runs.length > 0 || fill.summaries.some((summary) => summary.pending > 0);
  const prevRunsRef = useRef<{ signature: string; live: boolean } | null>(null);
  useEffect(() => {
    if (!runsSignature) return;
    const prev = prevRunsRef.current;
    prevRunsRef.current = { signature: runsSignature, live: anyLive };
    const progressed = prev === null || prev.signature !== runsSignature;
    if ((anyLive && progressed) || (prev !== null && prev.live && !anyLive)) void refreshLoaded();
  }, [runsSignature, anyLive, refreshLoaded]);

  // Pending cells the fills poll does not count (a webhook waiting for
  // its window) re-read on their own schedule, backing off while the
  // pending set holds still and restarting when it moves. The fills
  // poll is live while any column has rows in progress, a fill's or an
  // autofill's, and re-reads the rows as they move, so this stands down
  // while it is. Stops when nothing reads pending. Each re-read also
  // takes the column summaries (one idle read of the fills page), so the
  // tracker moves with the cells it counts.
  // A read that keeps failing is surfaced the way the fill poll's is
  // (one line, the cells holding still), never swallowed: a cell would
  // otherwise shimmer with no sign the page has lost the server.
  const pending = pendingSignature(rows);
  const [pendingTrouble, setPendingTrouble] = useState(false);
  const { refresh: refreshFills } = fill;
  useEffect(() => {
    if (!pending || anyLive) return;
    let attempt = 0;
    let failures = 0;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    function schedule() {
      timer = setTimeout(async () => {
        const read = await refreshLoaded();
        if (stopped) return;
        void refreshFills();
        failures = read ? 0 : failures + 1;
        setPendingTrouble(readsAreTroubled(failures));
        attempt += 1;
        schedule();
      }, pendingRefreshDelayMs(attempt));
    }
    schedule();
    return () => {
      stopped = true;
      if (timer !== null) clearTimeout(timer);
    };
  }, [pending, anyLive, refreshLoaded, refreshFills]);
  // Live, on a log: the rows and the signal re-read on its own turns.
  const [live, setLive] = useLive();
  const { troubled: liveTrouble } = useLiveRefresh(isLog && live, refreshSignal);
  // The page's ONE trouble fact, whichever loop saw it (a fill's poll,
  // the pending re-read, Live). The re-read loop's trouble counts only
  // while that loop runs (a pending cell, no live fill): its last word is
  // stale the moment it stands down.
  const pollTrouble = fill.pollTrouble || (pendingTrouble && Boolean(pending) && !anyLive) || liveTrouble;

  // The sheet OWNS the viewport (the grid band is the only
  // scroller), so body scroll locks while this route is mounted: the
  // full-screen-surface pattern, scoped here rather than globally
  // (ordinary pages keep the body's y-scroll). Restores on unmount.
  useEffect(() => {
    const previous = document.body.style.overflowY;
    document.body.style.overflowY = "hidden";
    return () => {
      document.body.style.overflowY = previous;
    };
  }, []);

  // The drawer's invoker (the sheet menu or the "+" header cell)
  // gets focus back on close: ref focus for an imperative gesture
  // outside a mount, per the house focus rules.
  const addColumnInvokerRef = useRef<HTMLElement | null>(null);
  // Only the AI kind keeps the drawer, where a prompt, a model,
  // outputs and tools have to be chosen; a plain column is named in
  // the grid.
  function openAddColumn(kind: AddColumnKind) {
    if (kind !== "ai" && kind !== "webhook") {
      columns.startPending(kind);
      return;
    }
    addColumnInvokerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setOpenDrawer(kind === "ai" ? { kind } : { kind, column: null });
  }
  // The same drawer on an existing webhook column, prefilled from its config.
  function openEditWebhook(column: WebhookColumn) {
    // The menu item that was clicked is unmounting; the menu button
    // that opened it survives and is where focus belongs afterwards.
    addColumnInvokerRef.current = document.getElementById(menuButtonId(column.key));
    setOpenDrawer({ kind: "webhook", column });
  }
  // An AI column's agent, opened from its column menu or its fill cell.
  function openEditAi(column: AiColumn) {
    addColumnInvokerRef.current = document.getElementById(menuButtonId(column.key));
    setOpenDrawer({ kind: "edit-ai", column });
  }
  function closeAddColumn() {
    setOpenDrawer(null);
    addColumnInvokerRef.current?.focus();
    addColumnInvokerRef.current = null;
  }

  async function removeColumn(column: SheetColumn): Promise<ColumnOutcome> {
    const outcome = await columns.remove(column);
    if (!outcome.ok) return outcome;
    // The values left with the column, so the loaded rows still
    // carry a key the sheet no longer has a header for.
    await refreshLoaded();
    return outcome;
  }

  // The webhook column is a structural write: nothing starts and no
  // row changes, so the summary echo is the whole reaction.
  async function submitWebhookColumn(body: WebhookColumnBody): Promise<ColumnOutcome> {
    const outcome = await columns.addWebhook(body);
    if (!outcome.ok) return outcome;
    closeAddColumn();
    router.refresh();
    return outcome;
  }

  async function saveWebhookColumn(key: string, body: WebhookColumnPatchBody): Promise<ColumnOutcome> {
    const outcome = await columns.saveWebhook(key, body);
    if (outcome.ok) closeAddColumn();
    return outcome;
  }

  // The agent row changes, not the sheet: the drawer closes, and the
  // fills read picks up nothing new until a run reads the agent.
  async function saveAiColumn(key: string, config: AgentConfig): Promise<ColumnOutcome> {
    const outcome = await columns.saveAi(key, config);
    if (outcome.ok) closeAddColumn();
    return outcome;
  }

  // Two requests: the create, then the fill. A refused create keeps
  // the drawer open on its refusal (the ask is what has to change).
  // Once the columns exist the drawer's work is done, so it closes
  // before the fill is asked for, and a refused fill is a toast on the
  // sheet: the column stays, fillable from its tracker once the cause
  // is fixed. A submission with no fill (a sheet with no rows) stops at
  // the create; the new column's tracker still needs its summary read.
  async function submitAiColumn({ body, fill: scope }: AiColumnSubmission): Promise<ColumnOutcome> {
    const added = await columns.addAi(body);
    if (!added.ok) return added;
    closeAddColumn();
    if (scope === null) {
      void fill.refresh();
      router.refresh();
      return { ok: true };
    }
    const refusal = await fillColumn(added.key, { maxRowCount: scope.maxRowCount });
    if (refusal) {
      // The create gave the new columns their summaries; a refused fill
      // re-attaches nothing, so read them here or the tracker holds its
      // loading state until a reload.
      void fill.refresh();
      toast.error(refusal, "Fill not started");
    }
    router.refresh();
    return { ok: true };
  }

  // A fill is a NEW run over the rows its agent never attempted (all of
  // them, or the next `rows` when the scoped ask named a count). The
  // COLUMN comes from the surface the user clicked and names the agent,
  // whose columns fill together. A refusal returns as the server's
  // verbatim detail for the caller to render.
  async function fillColumn(columnKey: string, opts: { maxRowCount?: number } = {}): Promise<string | null> {
    if (!columnKey) return GENERIC_FAILURE;
    const res = await postColumnFill(detail.id, columnKey, { max_row_count: opts.maxRowCount });
    if (redirectIfUnauthenticated(res)) return null;
    if (res.status !== "ok") return res.message;
    track(ANALYTICS_EVENT.FILL_STARTED, { scoped: opts.maxRowCount !== undefined });
    // The new run and its pending outcomes exist only server-side:
    // re-attach the poll loop (fire-and-forget; its promise settles
    // when the fill ENDS) and re-read the loaded rows.
    void fill.refresh();
    await refreshLoaded();
    return null;
  }

  // A value reaching a cell, pasted, typed or cleared (a blank): the
  // row swaps in on success (the hook's job); a refusal is the
  // server's sentence under a title naming the act, tier c (an
  // outcome, no form to attach it to); a failure that judged nothing
  // is the generic sentence bare, like every other mutation's; and no
  // sentence is the page leaving for login. A person's value on an AI
  // column counts as filled and a clear leaves it to fill, so the
  // tracker's totals re-read.
  async function writeCells(rowId: string, data: Record<string, string>, how: WriteHow) {
    const outcome = await setCells(rowId, data);
    if (!outcome.ok) {
      const title = REFUSED_TITLE[how];
      if (outcome.detail) toast.error(outcome.detail, outcome.refused ? title : undefined);
      return outcome;
    }
    void fill.refresh();
    return outcome;
  }
  // Many rows in one write (a pasted block, a cleared range): one
  // request, one toast, one re-read of the tracker. Cells the type
  // skipped are counted in one sentence, the first one's reason named.
  function writeRows(writes: RowWrite[], how: WriteHow, placeSkips = 0): Promise<RowsCellsOutcome> {
    const previous = rowsWritesRef.current;
    const next = (async () => {
      // Its outcome was the earlier gesture's to report.
      await previous.catch(() => undefined);
      return landRows(writes, how, placeSkips);
    })();
    rowsWritesRef.current = next;
    return next;
  }

  async function landRows(writes: RowWrite[], how: WriteHow, placeSkips: number): Promise<RowsCellsOutcome> {
    // Nothing the grid could send: only its skipped cells to say.
    const outcome: RowsCellsOutcome = writes.length > 0 ? await setRowsCells(writes) : NOTHING_SENT;
    if (!outcome.ok) {
      if (outcome.detail) toast.error(outcome.detail, outcome.refused ? REFUSED_TITLE[how] : undefined);
      return outcome;
    }
    // Some of the gesture landed, so the sentence carries no refused title.
    const typeSkips = { count: outcome.skipped.length, firstReason: outcome.skipped[0]?.detail ?? null };
    const unsaid = notWrittenSentence(DONE[how], typeSkips, placeSkips);
    if (unsaid) toast.error(unsaid);
    if (writes.length > 0) void fill.refresh();
    return outcome;
  }

  // A row's removal, once the grid's confirm has been answered (there
  // is no undo): the toast is the one word after. The footer's count
  // is the detail's, and the tracker's per-column counts are the
  // fills page's (the row's cells counted there): both re-read in
  // place.
  async function deleteRow(rowId: string) {
    const outcome = await removeRow(rowId);
    if (!outcome.ok) {
      if (outcome.detail) toast.error(outcome.detail, outcome.refused ? "Row not deleted" : undefined);
      return outcome;
    }
    toast.success("Row deleted.");
    void columns.reread();
    void fill.refresh();
    return outcome;
  }

  // Blank rows from the add-rows bar: the hook appends them (the rows
  // are the feedback, no toast), the footer takes the receipt's count,
  // and the first new row's first editable cell takes focus once it
  // has rendered, so typing can start at once. Blank rows arrive without
  // a workflow trigger, so the tracker has nothing new to show. A
  // refusal (the sheet full) is the server's sentence.
  const [addingRows, setAddingRows] = useState(false);
  function addRows(count: number) {
    if (addingRows) return;
    void (async () => {
      setAddingRows(true);
      const outcome = await appendRows(count);
      setAddingRows(false);
      if (!outcome.ok) {
        if (outcome.detail) toast.error(outcome.detail, outcome.refused ? "Rows not added" : undefined);
        return;
      }
      columns.setRowCount(outcome.rowCount);
      const first = detail.columns.find(isEditable);
      if (!first) return;
      requestAnimationFrame(() => {
        const root = document.querySelector(`[data-grid-id="${detail.id}"]`);
        focusCell(root, outcome.firstRowId, first.key);
      });
    })();
  }

  // Many rows' removal, once a confirm has been answered: the selection
  // bar's (its picked rows, after which focus lands on the header's
  // select all, the one box still there) and a cell range's (the rows it
  // spans; the grid moves focus past them). The toast counts what went,
  // the footer takes the receipt's count, the tracker's counts are the
  // fills page's, re-read in place, and the row selection empties.
  async function deleteRowsBy(body: RowSelectionBody) {
    const outcome = await removeRows(body);
    if (!outcome.ok) {
      if (outcome.detail) toast.error(outcome.detail, outcome.refused ? "Rows not deleted" : undefined);
      return outcome;
    }
    toast.success(outcome.deleted === 1 ? "1 row deleted." : `${outcome.deleted.toLocaleString("en-US")} rows deleted.`);
    selection.clear();
    columns.setRowCount(outcome.rowCount);
    void fill.refresh();
    return outcome;
  }

  function deleteRows() {
    return deleteRowsBy(toBody(selection.selection));
  }

  function focusSelectAll() {
    const box = scrollRef.current?.querySelector<HTMLElement>("[data-select-all]");
    box?.focus();
  }

  async function submitRename() {
    const next = titleDraft?.trim() ?? "";
    setTitleDraft(null);
    if (!next || next === detail.label) return;
    if (await columns.renameSheet(next)) router.refresh();
  }

  async function remove() {
    const res = await deleteSheet(detail.id);
    if (!ensureOk(res, toast)) return;
    toast.success("Sheet deleted.", detail.label);
    router.push(webRoutes.sheets);
    router.refresh();
  }

  async function exportCsv() {
    setExporting(true);
    try {
      await downloadSheetCsv(detail, { onUnauthenticated: () => (window.location.href = loginUrl(returnPath())) });
      toast.success("CSV downloaded.", detail.label);
    } catch {
      toast.error("Download failed part-way. Try again.");
    } finally {
      setExporting(false);
    }
  }

  return (
    // FILLS the page's pinned wrapper ([id]/page.tsx owns the
    // viewport calc and clips): three bands split the height; only
    // the grid band scrolls, the page itself never does. The sheet is
    // ONE white surface, all three bands: a toolbar or footer left on
    // the page's paper reads as chrome around a sheet rather than the
    // sheet's own edge.
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-hairline px-4 py-2">
        <div className="min-w-0">
          {!verbs.rename ? (
            <span title={detail.label} className="flex min-w-0 items-center gap-1.5 text-sm font-semibold text-foreground">
              {isLog && <SignalMarker className="text-signal" />}
              <span className="truncate">{detail.label}</span>
            </span>
          ) : titleDraft !== null ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void submitRename();
              }}
            >
              <Input
                autoFocus
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
                onBlur={() => void submitRename()}
                onKeyDown={(e) => {
                  // Escape cancels: unmounting fires no blur, so nothing
                  // commits.
                  if (e.key === "Escape") setTitleDraft(null);
                }}
                className="max-w-xs py-1 text-sm font-semibold"
                aria-label="Sheet name"
              />
            </form>
          ) : (
            <button
              type="button"
              onClick={() => setTitleDraft(detail.label)}
              title="Rename"
              className="group flex min-w-0 items-center gap-1.5 rounded text-left text-sm font-semibold text-foreground"
            >
              <span className="truncate group-hover:text-signal">{detail.label}</span>
              {/* Always visible (touch has no hover): the one hint the
                  title is editable. */}
              <Pencil aria-hidden className="h-3.5 w-3.5 shrink-0 text-faint group-hover:text-signal" />
            </button>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {confirmingDelete ? (
            // Destruction confirms IN PLACE (the same slot the verb came
            // from), naming what dies; the ONE shared ritual, no modal.
            <ConfirmDelete
              layout="inline"
              question="Delete this sheet?"
              consequence="This can't be undone."
              onCancel={() => setConfirmingDelete(false)}
              onDelete={() => void remove()}
            />
          ) : (
            <>
              <AddRowsDrawer sheetId={detail.id} open={addRowsOpen} onClose={() => setAddRowsOpen(false)} />
              {verbs.autofill && (
                <AutofillControl on={detail.autofill} onChange={(on) => void columns.setAutofill(on)} />
              )}
              {settingsHref !== null && (
                <LinkButton size="sm" variant="outline" href={settingsHref}>
                  {EDIT_SIGNAL_ACTION}
                </LinkButton>
              )}
              {offersSheetMenu && (
                <ActionMenu>
                  <ActionMenuTrigger>
                    <button
                      type="button"
                      aria-label="Sheet actions"
                      className="cursor-pointer rounded-md p-2 text-faint hover:bg-wash hover:text-foreground"
                    >
                      <MoreHorizontal aria-hidden className="h-5 w-5" />
                    </button>
                  </ActionMenuTrigger>
                  <ActionMenuContent>
                    {/* Column kinds behind one item, above the sheet's own
                        verbs. The kind is chosen at the gesture, so the
                        drawer opens already knowing what it is; the grid's
                        "+" cell offers the same choices. */}
                    {verbs.addColumns && (
                      <ActionMenuSub>
                        <ActionMenuSubTrigger>{ADD_COLUMN_LABEL}</ActionMenuSubTrigger>
                        <ActionMenuSubContent>
                          <AddColumnActionItems onPick={openAddColumn} />
                        </ActionMenuSubContent>
                      </ActionMenuSub>
                    )}
                    {verbs.addColumns && offersManagement && <ActionMenuSeparator />}
                    {verbs.addRows && (
                      <ActionMenuItem onSelectAfterClose={() => setAddRowsOpen(true)}>Add rows via API</ActionMenuItem>
                    )}
                    {verbs.exportCsv && (
                      <ActionMenuItem disabled={exporting || detail.row_count === 0} onSelect={() => void exportCsv()}>
                        {exporting ? "Exporting…" : "Export CSV"}
                      </ActionMenuItem>
                    )}
                    {verbs.delete && (
                      <ActionMenuItem className="text-danger" onSelectAfterClose={() => setConfirmingDelete(true)}>
                        Delete sheet
                      </ActionMenuItem>
                    )}
                  </ActionMenuContent>
                </ActionMenu>
              )}
            </>
          )}
        </div>
      </div>

      <UseAiDrawer
        open={openDrawer?.kind === "ai"}
        onClose={closeAddColumn}
        rowCount={detail.row_count}
        columns={detail.columns}
        onSubmit={submitAiColumn}
      />
      <EditAiDrawer
        open={openDrawer?.kind === "edit-ai"}
        column={openDrawer?.kind === "edit-ai" ? openDrawer.column : null}
        onClose={closeAddColumn}
        onSave={saveAiColumn}
        sheetId={detail.id}
        columns={detail.columns}
      />
      <SendWebhookDrawer
        open={openDrawer?.kind === "webhook"}
        column={openDrawer?.kind === "webhook" ? openDrawer.column : null}
        onClose={closeAddColumn}
        onAdd={submitWebhookColumn}
        onSave={saveWebhookColumn}
        onAddAiColumn={() => {
          closeAddColumn();
          openAddColumn("ai");
        }}
        sheetId={detail.id}
        sheetLabel={detail.label}
        columns={detail.columns}
        sampleRows={rows.map((row) => ({ id: row.id, data: row.data }))}
      />

      {period !== null && (
        <>
          <SignalBar
            log={log}
            period={period}
            refresh={refreshSignal}
            onReconnect={() => setAskingReconnect(true)}
            refreshRef={refreshButtonRef}
            live={live}
            onLiveChange={setLive}
          />
          <SignalBanner inBand settingsHref={settingsHref} log={log} onReconnect={() => setAskingReconnect(true)} />
          <ReconnectDialog
            open={askingReconnect}
            onClose={() => setAskingReconnect(false)}
            refresh={refreshSignal}
            onReconnected={() => refreshButtonRef.current?.focus()}
          />
        </>
      )}

      {/* The scroll region's parent holds the selection bar over it:
          the bar floats at the region's bottom, not the sheet's. */}
      <div className="relative flex min-h-0 flex-1">
      <div className="relative min-h-0 min-w-0 flex-1">
        <div ref={scrollRef} className="h-full overflow-auto">
          <SheetGrid
            sheetId={detail.id}
            logged={isLog}
            emptyNote={period === null ? undefined : emptyPeriodNote(period)}
            scrollRef={scrollRef}
            columns={detail.columns}
            rows={rows}
            searchProvider={searchProvider}
            details={details}
            fills={{
              runs: fill.runs,
              summaries: fill.summaries,
              pollTrouble,
              rowCount: detail.row_count,
              entryActionIds: detail.entry_action_ids,
              onStop: fill.stop,
              onFill: fillColumn,
            }}
            onAddColumn={openAddColumn}
            onReorder={columns.reorder}
            onRenameColumn={columns.rename}
            onDeleteColumn={removeColumn}
            onEditWebhook={openEditWebhook}
            onEditAi={openEditAi}
            pendingColumn={columns.pendingColumn}
            onNamePending={(label) => void columns.namePending(label)}
            onSetCells={writeCells}
            onSetRows={writeRows}
            onRemoveRow={deleteRow}
            onRemoveRows={(rowIds) => deleteRowsBy({ row_ids: rowIds })}

            selection={{
              isSelected: selection.isSelected,
              selecting: !selection.empty,
              headerState: selection.headerState,
              disabled: isLog ? rows.length === 0 : detail.row_count === 0,
              onToggle: (rowId, range) => selection.toggle(rowId, { range }),
              onToggleAll: selection.toggleAll,
            }}
          />
          {!hasMore && verbs.addRows && <AddRowsBar busy={addingRows} onAdd={addRows} />}
          {hasMore && (
            <>
              <div ref={sentinelRef} aria-hidden />
              <div className="border-t border-hairline p-3 text-center">
                <Button size="sm" variant="ghost" loading={loadingMore} onClick={() => void loadMore()}>
                  {/* A log's period holds an unknown share of its rows. */}
                  {!isLog
                    ? `Load more (${rows.length.toLocaleString("en-US")} of ${detail.row_count.toLocaleString("en-US")})`
                    : "Load more"}
                </Button>
              </div>
            </>
          )}
        </div>
        <SelectionBar
          count={selection.count}
          onDeselect={selection.clear}
          onDelete={deleteRows}
          onEmptied={focusSelectAll}
        />
      </div>
      {detailsRow && detailsColumn && (
        <CellDetailsPanel
          // One panel per cell: a move starts it fresh, a pending Use
          // answer included.
          key={`${detailsRow.id}:${detailsColumn.key}`}
          target={{ row: detailsRow, column: detailsColumn }}
          columns={detail.columns}
          searchProvider={searchProvider}
          onClose={closeDetails}
          detail={fetchDetail}
          write={(rowId, columnKey, value) => writeCells(rowId, { [columnKey]: value }, "typed")}
          draft={details.drafts[cellKey(details.open!)]}
          onDraft={(draft) => details.setDraft(details.open!, draft)}
          takeFocus={details.focusRequest === cellKey(details.open!)}
          onFocusTaken={details.focusTaken}
        />
      )}
      </div>

      <div className="flex shrink-0 items-center justify-between gap-3 border-t border-hairline px-4 py-1.5">
        {/* The count abbreviates under width pressure (the word drops
            below sm); the glance is one short line by design, so the
            band never wraps. */}
        <p className="shrink-0 whitespace-nowrap text-xs text-muted">
          {detail.row_count.toLocaleString("en-US")}
          <span className="hidden sm:inline">{" rows"}</span>
        </p>
        <div className="flex min-w-0 flex-col items-end gap-1">
          <FillsGlance summaries={fill.summaries} liveRunIds={fill.runs.map((run) => run.id)} />
          {pollTrouble && (
            // Client-only fact, phrased as one: the page cannot see the
            // server, so it claims nothing about the fill itself. It is
            // the PAGE's trouble, so it renders once, under the band
            // beside the glance (which is passive and cannot carry it).
            <p className="text-xs text-warning">{"Progress updates aren't reaching this page; still retrying."}</p>
          )}
        </div>
      </div>
    </div>
  );
}
