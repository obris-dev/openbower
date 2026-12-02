// Sheets: the sheets CRUD the app backend serves locally. The client
// names outcomes as a result union; the caller decides what each means
// for the UI.

import {
  CellDetailWireSchema,
  CellStateWireSchema,
  SheetRowWireSchema,
  type SheetRowWire,
  ColumnAgentWireSchema,
  ColumnFillSummarySchema,
  FillErrorSchema,
  FillRunPageSchema,
  FillRunWireSchema,
  FoldersListSchema,
  FolderSummarySchema,
  ImportResultSchema,
  IngestColumnSchema,
  SheetColumnSchema,
  SheetDetailSchema,
  PlainColumnSchema,
  SheetRowsPageSchema,
  SheetsPageSchema,
  SheetSummarySchema,
  RowsAddedSchema,
  RowsCellsSetSchema,
  RowsDeletedSchema,
  WebhookColumnConfigWireSchema,
  WebhookColumnPreviewResponseSchema,
  WebhookColumnTestResponseSchema,
  WIRE_BOUNDS,
  WIRE_CONSTANTS,
  type AgentConfig,
  type IngestColumn,
  type IngestSchema,
  type ColumnFillSummary,
  type ColumnAgentWire,
  type FillRunPage,
  type FillRunWire,
  type FoldersList,
  type FolderSummary,
  type ImportResult as WireImportResult,
  type SheetColumn as WireSheetColumn,
  type SheetDetail as WireSheetDetail,
  type SheetRowsPage,
  type SheetsPage as WireSheetsPage,
  type SheetSummary as WireSheetSummary,
  type PlainColumn,
  type RowsAdded,
  type RowsDeleted,
  type WebhookColumnConfigWire,
} from "@bower/schema";

import { z } from "zod";

import { http, request, type ApiResult } from "./request.ts";
import { apiRoutes } from "./routes.ts";
import { TolerantWebhookDeliveryWireSchema, type RenderableDelivery } from "./webhooks.ts";

// Rows paging, owned once: the server-rendered first page mirrors the
// backend's DEFAULT_ROWS_PAGE, the client pages its MAX_ROWS_PAGE.
export const ROWS_FIRST_PAGE = 50;
export const ROWS_PAGE_LIMIT = 200;

export type {
  ColumnFillSummary,
  ColumnAgentWire,
  FillRunPage,
  FillRunWire,
  FoldersList,
  FolderSummary,
  SheetRowsPage,
  RowsAdded,
  RowsDeleted,
};
// Re-exported so app code never imports @bower/schema directly (the
// schema package has exactly one consumer: this one).
export type { AiColumn, FillError, SheetRowWire, PlainColumn, WebhookColumn, WebhookColumnConfigWire } from "@bower/schema";

/** A column kind this bundle has never heard of. A CLIENT member, not
 * one of the server's: the sheet renders its values like a plain
 * column's and the export and payload picker carry them (they are
 * data the user can see), but it claims nothing else for the column:
 * no tracker cell, no fill verbs, no place among the columns a webhook
 * waits on. Mapping it onto `plain` would assert the column holds
 * hand-written data, which the bundle cannot know. */
export const UNKNOWN_COLUMN_KIND = "unknown_kind" as const;
export type UnknownColumn = Pick<PlainColumn, "key" | "label" | "type"> & { kind: typeof UNKNOWN_COLUMN_KIND };
/** A column as the CLIENT holds it: the contract's kinds plus the
 * unknown member the tolerant read produces. App code narrows on
 * `kind`; the contract's members keep their fields. These carry the
 * wire names on purpose, unlike the Renderable* row types: the
 * widening happens inside the parse (a transform), so the parsed value
 * IS the client shape and the strict wire twin is unreachable from app
 * code, which is what "app code imports only @bower/api" buys. The
 * row types widen after the parse and so need a second name. */
export type SheetColumn = WireSheetColumn | UnknownColumn;
export type ColumnKind = SheetColumn["kind"];

/** Whether a column's values arrive with the row and are never a
 * person's to edit or delete (a signal's base columns). A kind this
 * bundle does not know carries no flag, so it claims none. */
export function isImmutable(column: SheetColumn): boolean {
  if (column.kind === UNKNOWN_COLUMN_KIND) return false;
  return column.immutable;
}
/** A sheet's kind, as the server names it: standard (a person's), or
 * log (a signal fills it). */
export const SHEET_KIND = { STANDARD: "standard", LOG: "log" } as const;
// A kind this bundle has not heard of reads as this client-only member,
// which offers no verb: every real kind decides which of a sheet's
// actions the server takes, and a stale bundle cannot know that.
export const UNKNOWN_SHEET_KIND = "unknown_kind" as const;
export type SheetKind = (typeof SHEET_KIND)[keyof typeof SHEET_KIND] | typeof UNKNOWN_SHEET_KIND;
export type SheetSummary = Omit<WireSheetSummary, "columns" | "kind"> & { columns: SheetColumn[]; kind: SheetKind };
/** One list as its SHEET holds it: the summary plus its entry actions
 * (where a fill may start). The detail door (GET and PATCH) and every
 * write to the columns array answer with this. */
export type SheetDetail = Omit<WireSheetDetail, "columns" | "kind"> & { columns: SheetColumn[]; kind: SheetKind };
export type SheetsPage = Omit<WireSheetsPage, "items"> & { items: SheetSummary[] };
export type ImportResult = Omit<WireImportResult, "sheet"> & { sheet: SheetSummary };

// The columns array is read TOLERANTLY, like fill statuses and cell
// states: a kind added server-side must not fail every open sheet's
// parse. A column carrying an unheard-of tag keeps its base fields and
// reads as the unknown member; a column with NO tag still refuses, as
// the server refuses it (nothing the server writes lacks one).
// The catch-all admits only a tag the contract does not know: a known
// kind whose body fails its own member is a broken column, refused
// like any other bad response rather than hidden as unknown. It reads
// the base fields, and the label bound is the server's to enforce.
// A display type this bundle has not heard of renders as text on a
// column of ANY kind, so a type added server-side never fails the sheet.
const KNOWN_COLUMN_KINDS = new Set<string>(SheetColumnSchema.options.map((member) => member.shape.kind.unwrap().value));
const KNOWN_COLUMN_TYPES = new Set<string>(PlainColumnSchema.shape.type.options);
const UnknownColumnSchema = z
  .object({
    kind: z.string().refine((kind) => !KNOWN_COLUMN_KINDS.has(kind)),
    key: z.string(),
    label: z.string(),
    type: PlainColumnSchema.shape.type,
  })
  .transform((column): UnknownColumn => ({ ...column, kind: UNKNOWN_COLUMN_KIND }));

function withKnownType(column: unknown): unknown {
  if (typeof column !== "object" || column === null) return column;
  const type = (column as { type?: unknown }).type;
  if (typeof type !== "string" || KNOWN_COLUMN_TYPES.has(type)) return column;
  return { ...column, type: "text" satisfies ColumnType };
}

const TolerantSheetColumnSchema = z.preprocess(withKnownType, z.union([SheetColumnSchema, UnknownColumnSchema]));
const KNOWN_SHEET_KINDS = new Set<string>(SheetSummarySchema.shape.kind.options);
const TolerantSheetKindSchema = z.string().transform((kind): SheetKind => {
  if (KNOWN_SHEET_KINDS.has(kind)) return kind as SheetKind;
  // Loud in the console, quiet on the page: the sheet still opens.
  console.error(`Unknown sheet kind "${kind}": this sheet offers no actions until the app is updated.`);
  return UNKNOWN_SHEET_KIND;
});
export const TolerantSheetSummarySchema = SheetSummarySchema.extend({
  kind: TolerantSheetKindSchema,
  columns: z.array(TolerantSheetColumnSchema).default([]),
});
// `entry_action_ids` stays REQUIRED, against the default-new-fields
// precedent below: this bundle's fill route and create semantics need
// this server anyway, so an older server is not a case to tolerate, and
// a defaulted [] would silently hide every Fill control instead.
export const TolerantSheetDetailSchema = SheetDetailSchema.extend({
  kind: TolerantSheetKindSchema,
  columns: z.array(TolerantSheetColumnSchema).default([]),
});
export const TolerantSheetsPageSchema = SheetsPageSchema.extend({ items: z.array(TolerantSheetSummarySchema) });
const TolerantImportResultSchema = ImportResultSchema.extend({ sheet: TolerantSheetSummarySchema });

/** One cell's wire state, derived from the sidecar's own record so a
 * cause added server-side reaches every consumer through the regen:
 * `pending` is the in-flight shimmer, the rest are terminal blank
 * causes. `filled` travels only when the run that filled the cell
 * had a degraded tool (the mark beside the value); a value with no
 * entry IS filled and clean, and never-attempted is an absence. */
export type CellStateWire = SheetRowWire["states"][string];
export type CellState = CellStateWire["state"];
/** Tool -> the status code its door reported for the run that wrote
 * a cell ("open" for a tool that served). The vocabularies per tool
 * come off the contract (TOOL_STATUSES): base codes every tool shares
 * plus a tool's own; an unknown code renders the generic line. */
export type ToolStatuses = Record<string, string>;
export const TOOL_STATUSES = WIRE_CONSTANTS.TOOL_STATUSES;
export type ToolKey = keyof typeof TOOL_STATUSES;
export type ToolStatus = (typeof TOOL_STATUSES)[ToolKey][number];

// Fill facts off the contract document (never hand-copied): the
// heartbeat-staleness threshold the progress chip judges against, and
// the per-row retry patience and per-run search bound the consent
// footer cites.
export const ROW_LEASE_STALE_SECONDS = WIRE_CONSTANTS.ROW_LEASE_STALE_SECONDS;
/** The rows one many-row cells write may name; a larger gesture is not
 * sent (never split, so it stays one write). */
export const MAX_ROWS_PER_CELLS_WRITE = WIRE_CONSTANTS.MAX_ROWS_PER_CELLS_WRITE;
// The SETTLED partition of CellState, off the contract document: the
// model's own verdicts, how the sheet SPEAKS (a quiet word rather than
// a warning), not what a fill targets: no attempted cell is re-asked.
// The client derives its words-vs-dot split from this, never a
// hand-retyped list beside its copy.
// The whole cause vocabulary this bundle knows, read off the generated
// schema so it cannot drift from the contract.
// `.options`, the documented accessor its siblings use
// (COLUMN_TYPES, AGENT_PROVIDERS), not zod's internal `.def`
// shape: reaching into internals returns undefined on a minor
// bump rather than failing, and every cause would silently map
// to unknown.
export const CELL_STATES = CellStateWireSchema.shape.state.options;
export const SETTLED_CELL_STATES = WIRE_CONSTANTS.SETTLED_CELL_STATES;
export type SettledCellState = (typeof SETTLED_CELL_STATES)[number];

// The fill refusals a client CLASSIFIES by code, mirroring the
// server's FillErrorCode (lists/constants.py): the one the client
// RE-READS on (the stale column order, so the next move is judged
// against the set the sheet actually has) and the three whose
// offending surface is the OUTPUTS (they name what the fill would
// write, so the drawer marks that pane). Every other refusal renders
// through its verbatim detail alone and needs no name here. A fill
// never refuses on a grown sheet: its range is the rows that existed
// at the click, and a row added after waits for the next fill.
export const COLUMN_ORDER_STALE_CODE = "column_order_stale";
export const COLUMN_COLLISION_CODE = "column_collision";
export const RESERVED_KEY_CODE = "reserved_key";
export const DERIVED_KEY_COLLISION_CODE = "derived_key_collision";
// The column edit's refusals routed to a field: the outputs are columns
// on a sheet, and the model cannot run here.
export const AGENT_OUTPUTS_IN_USE_CODE = "agent_outputs_in_use";
export const MODEL_UNRUNNABLE_CODE = "model_unrunnable";

/** The AI-column add's POST body (the server's AiColumnRequest): the
 * quick config XOR an existing agent (its OUTPUTS are the columns; no
 * column label rides the request). Creating the columns starts no
 * fill; postColumnFill does. */
export type AiColumnBody = {
  config?: AgentConfig;
  agent_id?: string;
};

// Column-type OPTIONS derive from the generated contract (a type
// added or removed server-side reaches every consumer through the
// regen, never through a hand-retyped list).
// Every kind shares the base's key, label, and type, so any one
// kind's projection is the base's; plain is the kind with nothing else.
export const COLUMN_TYPES = PlainColumnSchema.shape.type.options;
export const COLUMN_LABEL_MAX_LENGTH: number = WIRE_BOUNDS.PlainColumn.label.maxLength;
export const COLUMN_KEY_MAX_LENGTH: number = WIRE_BOUNDS.PlainColumn.key.maxLength;
/** Keys no column may take (they shadow a route): the server's set. */
export const RESERVED_COLUMN_KEYS: readonly string[] = WIRE_CONSTANTS.RESERVED_COLUMN_KEYS;
/** A sheet's label at most (and so a signal's name), the server's bound. */
export const SHEET_LABEL_MAX_LENGTH: number = WIRE_CONSTANTS.SHEET_LABEL_MAX_LENGTH;
export type ColumnType = SheetColumn["type"];

/** One definition of a column's numeric-ness: right-alignment in the
 * table and the export's formula-guard skip must agree. */
export function isNumericColumn(column: SheetColumn): boolean {
  return column.type === "number" || column.type === "currency";
}

export async function fetchSheetsPage(after?: string): Promise<ApiResult<SheetsPage>> {
  const suffix = after ? `?after=${encodeURIComponent(after)}` : "";
  return http.get(`${apiRoutes.sheets.index}${suffix}`, TolerantSheetsPageSchema);
}

// The walk's bound counts PAGES, not items: an item bound never
// terminates on an empty-page-with-cursor answer, and overshoots its
// stated cap by up to a page. Binary.
const MAX_LIST_PAGES = 8;

/** Every list, walking the keyset cursor to MAX_LIST_PAGES: dropdown
 * consumers must not silently truncate at one page, and when the
 * bound itself truncates, the CALLER hears it (no silent caps: a
 * console.warn reaches nobody). */
export async function fetchAllSheets(): Promise<ApiResult<{ items: SheetSummary[]; truncated: boolean }>> {
  const items: SheetSummary[] = [];
  let after: string | undefined;
  let truncated = false;
  for (let page = 0; page < MAX_LIST_PAGES; page += 1) {
    const result = await fetchSheetsPage(after);
    if (result.status !== "ok") return result;
    items.push(...result.data.items);
    if (!result.data.next_cursor) break;
    after = result.data.next_cursor;
    truncated = page === MAX_LIST_PAGES - 1;
  }
  return { status: "ok", data: { items, truncated } };
}

export async function fetchSheet(id: string): Promise<ApiResult<SheetDetail>> {
  return http.get(apiRoutes.sheets.detail(id), TolerantSheetDetailSchema);
}

// A cause this bundle has never heard of (a server ahead of the app)
// renders as the RETRYABLE dot: it promises the least, which is the
// safe thing to say about a cause we cannot name.
// The status enum is the SERVER's, and this bundle predates the next
// contract: strict-parsing it would turn one added member into a
// whole-page parse failure, which use-fill reads as a blip, so the
// poll backs off to its ceiling and the sheet says updates are not
// reaching it while the fill runs perfectly well. Widen the read and
// map the unknown member to the value that promises LEAST: RUNNING
// keeps the loop alive and claims nothing terminal.
const UNKNOWN_FILL_STATUS: FillRunWire["status"] = "running";
const FILL_STATUSES = new Set<string>(FillRunWireSchema.shape.status.options);
const TolerantFillRunWireSchema = FillRunWireSchema.extend({ status: z.string() });
// The summary's current_status is the same server-owned enum plus "";
// it gets the same tolerance for the same reason (one added member
// must not fail the whole poll for every open sheet).
const TolerantFillRunPageSchema = FillRunPageSchema.extend({
  runs: z.array(TolerantFillRunWireSchema),
  // Both new fields default here, NOT just widen: a server from
  // before they shipped omits them entirely, and a required key
  // would fail the whole poll for exactly the bundle-newer-than-
  // server case this tolerance exists for.
  columns: z
    .array(
      ColumnFillSummarySchema.extend({
        current_status: z.string().default(""),
        last_error: FillErrorSchema.nullable().default(null),
      }),
    )
    .default([]),
});

function knownStatus(status: string): FillRunWire["status"] {
  return (FILL_STATUSES.has(status) ? status : UNKNOWN_FILL_STATUS) as FillRunWire["status"];
}

// A summary status this bundle has never heard of maps to "", the
// member that CLAIMS nothing: unlike a run's status (where membership
// on the live page already carries liveness and the value only feeds
// the loop), current_status is rendered as a claim (the glance's
// "Filling", the cell's failed word, the recovery verb), and mapping
// an unknown onto a real member asserts a fact this bundle cannot
// know. Liveness is not lost: a live run of any unheard-of status
// still rides the runs page, whose own tolerance keeps the loop
// alive.
function knownSummaryStatus(status: string): ColumnFillSummary["current_status"] {
  if (status === "" || FILL_STATUSES.has(status)) return status as ColumnFillSummary["current_status"];
  return "";
}

/** A cause this bundle has never heard of. A CLIENT member, not one
 * of the server's: mapping it onto a real state made the cell assert
 * a fact it cannot know (the old choice, model_error, renders "The
 * model errored"). It sorts with the retryable causes, which is the
 * honest half: an unrecognised cause has not been shown to settle. */
export const UNKNOWN_CELL_STATE = "unknown_cause" as const;
export type RenderableCellState = CellState | typeof UNKNOWN_CELL_STATE;
/** One cell's state as the CLIENT holds it: the word (admitting the
 * unknown member) plus the tool statuses of the run that wrote it. */
export type RenderableCellStateWire = { state: RenderableCellState; tools: ToolStatuses; unconfirmed?: string };
/** A row as the CLIENT holds it: the states record (every node
 * column's, AI and Send webhook alike) admits the unknown member the
 * tolerant read produces, which the wire type cannot. */
export type RenderableSheetRow = Omit<SheetRowWire, "states"> & {
  states: Record<string, RenderableCellStateWire>;
};
export type RenderableSheetRowsPage = Omit<SheetRowsPage, "items"> & { items: RenderableSheetRow[] };
// Rows parse states TOLERANTLY: strict-parsing an unknown cause would
// fail the whole page, and a sheet that will not render is a worse
// answer than a cell whose dot is cautious. A bare string is the
// shape a server from before tool statuses shipped; it reads as that
// state with no tool facts.
const TolerantCellStateSchema = z.union([
  z.string(),
  z.object({
    state: z.string(),
    tools: z.record(z.string(), z.string()).default({}),
    unconfirmed: z.string().default(""),
  }),
]);
const TolerantSheetRowSchema = SheetRowWireSchema.extend({
  states: z.record(z.string(), TolerantCellStateSchema).default({}),
});
export const TolerantSheetRowsPageSchema = SheetRowsPageSchema.extend({
  items: z.array(TolerantSheetRowSchema),
});
// The INPUT shape: the server fetch hands its parsed page over too, and
// a state from before a field existed carries none of it.
type TolerantCellState = z.input<typeof TolerantCellStateSchema>;
type TolerantSheetRow = z.infer<typeof TolerantSheetRowSchema>;

/** One page of a sheet's rows in sheet order. `since` (an ISO instant)
 * bounds a log's rows to those logged at or after it; a standard sheet
 * takes none. */
export async function fetchSheetRows(
  id: string,
  opts: { after?: string; limit?: number; since?: string } = {},
): Promise<ApiResult<RenderableSheetRowsPage>> {
  const params = new URLSearchParams();
  if (opts.after) params.set("after", opts.after);
  if (opts.limit) params.set("limit", String(opts.limit));
  if (opts.since) params.set("since", opts.since);
  const qs = params.toString();
  const res = await http.get(`${apiRoutes.sheets.rows(id)}${qs ? `?${qs}` : ""}`, TolerantSheetRowsPageSchema);
  if (res.status !== "ok") return res;
  return { ...res, data: renderablePage(res.data) };
}

/** The tolerant read's second half: narrow each state to something
 * this bundle can render. Exported because the SERVER fetch parses
 * the same endpoint, where a strict enum would fail the whole page
 * render rather than one poll. */
export function renderablePage(page: {
  items: { states: Record<string, TolerantCellState> }[];
}): RenderableSheetRowsPage {
  return {
    ...(page as unknown as RenderableSheetRowsPage),
    items: page.items.map(renderableRow),
  };
}

function renderableRow(item: { states: Record<string, TolerantCellState> }): RenderableSheetRow {
  const known = new Set<string>(CELL_STATES);
  const narrow = (entry: TolerantCellState): RenderableCellStateWire => {
    const state = typeof entry === "string" ? entry : entry.state;
    const tools = typeof entry === "string" ? {} : (entry.tools ?? {});
    const unconfirmed = typeof entry === "string" ? "" : (entry.unconfirmed ?? "");
    const narrowed = { state: (known.has(state) ? state : UNKNOWN_CELL_STATE) as RenderableCellState, tools };
    // Present only when there is one: an absent answer is the common case.
    return unconfirmed ? { ...narrowed, unconfirmed } : narrowed;
  };
  return {
    ...(item as unknown as RenderableSheetRow),
    states: Object.fromEntries(Object.entries(item.states).map(([key, entry]) => [key, narrow(entry)])),
  };
}

/** A person's cell values on one row, replacing what is there. The
 * 200 body is the row with its states, so the sheet swaps it in. A
 * refusal (the type, a column that takes no value) is the server's
 * own sentence in `message`. */
export async function setSheetRowCells(
  id: string,
  rowId: string,
  data: Record<string, string>,
): Promise<ApiResult<RenderableSheetRow>> {
  const res = await http.patch(apiRoutes.sheets.row(id, rowId), TolerantSheetRowSchema, { data });
  if (res.status !== "ok") return res;
  return { ...res, data: renderableRow(res.data as TolerantSheetRow) };
}

const TolerantRowsCellsSetSchema = RowsCellsSetSchema.extend({ rows: z.array(TolerantSheetRowSchema) });
export type RenderableRowsCellsSet = Omit<z.infer<typeof RowsCellsSetSchema>, "rows"> & {
  rows: RenderableSheetRow[];
};

/** A person's cell values on many rows in ONE write (a pasted block, a
 * cleared range): the rows written come back with their states to swap
 * in; a value outside its column's type is skipped and listed in
 * `refused` with the server's sentence; a row gone meanwhile is in
 * `missing`. A column no person can set refuses the whole write. */
export async function setSheetRowsCells(
  id: string,
  rows: { row_id: string; data: Record<string, string> }[],
): Promise<ApiResult<RenderableRowsCellsSet>> {
  const res = await http.patch(apiRoutes.sheets.rows(id), TolerantRowsCellsSetSchema, { rows });
  if (res.status !== "ok") return res;
  return { ...res, data: { ...res.data, rows: res.data.rows.map(renderableRow) } };
}

// The contract's level enum, out of the details' nullable field.
const LEVEL_ENUM = CellDetailWireSchema.shape.level.unwrap().options[0];
/** How sure the model was of an answer, as a person reads it (the
 * server's levels, highest first). */
export const CONFIDENCE_LEVELS = LEVEL_ENUM.options;
export type ConfidenceLevel = z.infer<typeof LEVEL_ENUM>;
/** A cell's details as the CLIENT holds them: a level this bundle has
 * never heard of reads as no level, which claims the least. */
export type CellDetail = Omit<z.infer<typeof CellDetailWireSchema>, "level" | "state"> & {
  state: string | null;
  level: ConfidenceLevel | null;
};
const TolerantCellDetailSchema = CellDetailWireSchema.extend({
  state: z.string().nullable().default(null),
  level: z.string().nullable().default(null),
});

/** What a cell's record says about it, read when a person opens the
 * cell: its state, and for an agent's answer how sure and why. */
export async function fetchCellDetail(id: string, rowId: string, key: string): Promise<ApiResult<CellDetail>> {
  const res = await http.get(apiRoutes.sheets.cell(id, rowId, key), TolerantCellDetailSchema);
  if (res.status !== "ok") return res;
  const known = (CONFIDENCE_LEVELS as readonly string[]).includes(res.data.level ?? "");
  return { ...res, data: { ...res.data, level: known ? (res.data.level as ConfidenceLevel) : null } };
}

export async function deleteSheetRow(id: string, rowId: string): Promise<ApiResult<null>> {
  return http.delete(apiRoutes.sheets.row(id, rowId));
}

/** What a rows delete names: the rows, or every row but the ones to
 * keep (a select all with some unticked; the server judges "all"
 * under its own lock, so the page never has to hold the whole
 * sheet). */
export type RowSelectionBody = { row_ids: string[] } | { all: true; keep: string[] };

/** A selection of rows deleted at once; the receipt is the contract's
 * RowsDeleted, so the footer's count moves without a re-read. */
export async function deleteSheetRows(id: string, body: RowSelectionBody): Promise<ApiResult<RowsDeleted>> {
  return http.deleteWithBody(apiRoutes.sheets.rows(id), RowsDeletedSchema, body);
}

export async function updateSheet(
  id: string,
  patch: { label?: string; folder_id?: string; autofill?: boolean },
): Promise<ApiResult<SheetDetail>> {
  return http.patch(apiRoutes.sheets.detail(id), TolerantSheetDetailSchema, patch);
}

export async function createSheet(label: string): Promise<ApiResult<SheetSummary>> {
  return http.post(apiRoutes.sheets.index, TolerantSheetSummarySchema, { label });
}

export async function fetchFolders(): Promise<ApiResult<FoldersList>> {
  return http.get(apiRoutes.sheets.folders, FoldersListSchema);
}

export async function createFolder(label: string): Promise<ApiResult<FolderSummary>> {
  return http.post(apiRoutes.sheets.folders, FolderSummarySchema, { label });
}

export async function renameFolder(id: string, label: string): Promise<ApiResult<FolderSummary>> {
  return http.patch(apiRoutes.sheets.folder(id), FolderSummarySchema, { label });
}

export async function deleteFolder(id: string): Promise<ApiResult<null>> {
  return http.delete(apiRoutes.sheets.folder(id));
}

export async function deleteSheet(id: string): Promise<ApiResult<null>> {
  return http.delete(apiRoutes.sheets.detail(id));
}

/** The append's receipt with its rows renderable: the counts, and the
 * rows made in the page's own shape. */
export type RenderableRowsAdded = Omit<RowsAdded, "rows"> & { rows: RenderableSheetRow[] };

const TolerantRowsAddedSchema = RowsAddedSchema.extend({ rows: z.array(TolerantSheetRowSchema) });

/** Manual append (bounded); the receipt is the contract's RowsAdded,
 * its rows parsed as tolerantly as a page's. */
export async function addSheetRows(
  id: string,
  rows: Record<string, string>[],
): Promise<ApiResult<RenderableRowsAdded>> {
  const res = await http.post(apiRoutes.sheets.rows(id), TolerantRowsAddedSchema, { rows });
  if (res.status !== "ok") return res;
  return { ...res, data: { ...res.data, rows: res.data.rows.map(renderableRow) } };
}

export async function importSheetCsv(file: File, label?: string): Promise<ApiResult<ImportResult>> {
  const form = new FormData();
  form.set("file", file);
  if (label) form.set("label", label);
  return http.post(apiRoutes.sheets.import, TolerantImportResultSchema, form);
}

/** Append one BLANK column (no fill): the key derives server-side
 * from the label, through the same rule fill columns use, so an AI
 * column that would land on the same key refuses rather than minting
 * a sibling. Refusals
 * (reserved key, duplicate, cap) surface through the funnel as the
 * server's verbatim detail plus code; the 200 body is the updated
 * list detail. */
export async function postColumn(
  id: string,
  body: { label: string; type: ColumnType },
): Promise<ApiResult<SheetDetail>> {
  return http.post(apiRoutes.sheets.columns(id), TolerantSheetDetailSchema, body);
}

/** Reorder the sheet's columns, sending the WHOLE key order.
 *
 * Not a move instruction: the server checks the submitted keys are a
 * permutation of the ones it holds, which a (from, to) pair cannot be
 * checked against, and refuses with 409 when a teammate has added or
 * deleted a column since this client read the sheet. The 200 body is
 * the updated list detail, so the caller renders the SERVER's order
 * rather than trusting its own optimistic move. */
export async function reorderColumns(id: string, keys: string[]): Promise<ApiResult<SheetDetail>> {
  return http.patch(apiRoutes.sheets.columnOrder(id), TolerantSheetDetailSchema, { keys });
}

/** Relabel one column. The KEY is the address and never changes: row
 * data is keyed on it server-side, so a key that followed the label
 * would strand every cell the column holds. */
export async function renameColumn(id: string, key: string, label: string): Promise<ApiResult<SheetDetail>> {
  return http.patch(apiRoutes.sheets.column(id, key), TolerantSheetDetailSchema, { label });
}

/** Delete one column and everything in it. Any column, not only an AI
 * one. The body is the updated list detail, so the sheet re-renders its
 * columns from the response. */
export async function deleteColumn(id: string, key: string): Promise<ApiResult<SheetDetail>> {
  // Through `request` rather than `http.delete`, which is the
  // no-content form: this DELETE answers with the updated list detail, so
  // the sheet re-renders its columns from the response like it does
  // after every other columns write.
  return request(apiRoutes.sheets.column(id, key), TolerantSheetDetailSchema, { method: "DELETE" });
}

/** Add an AI column set (one column per agent output); starts no
 * fill. The body is the updated list detail, so the sheet re-renders its
 * columns from the response. Refusals (caps, occupied-key collisions,
 * an unrunnable model) surface through the funnel as the server's
 * verbatim detail plus code. */
export async function postAiColumn(id: string, body: AiColumnBody): Promise<ApiResult<SheetDetail>> {
  return http.post(apiRoutes.sheets.aiColumn(id), TolerantSheetDetailSchema, body);
}

/** Fill a column: the one way a fill starts, from the drawer right
 * after the column is created or from the column's tracker. A NEW fill
 * over the column's rows never attempted (a row that ran, whatever came
 * of it, is never re-run and never re-billed; appended rows are
 * covered). The column names everything and the fill reads the agent's
 * config live; the one optional body fact is `max_row_count`, scoping
 * the fill to the next N such rows (omitted means all of them, and the
 * server owns the true eligible count either way). Refusals
 * (same-column active, caps, nothing left to fill) surface through the
 * funnel as the server's verbatim detail plus code; the 201 body is the
 * run envelope to attach to. */
export async function postColumnFill(
  id: string,
  columnKey: string,
  opts: { max_row_count?: number } = {},
): Promise<ApiResult<FillRunWire>> {
  // The option is named for the wire key it writes: DRF drops a body
  // key it does not declare without complaining, so a name that drifts
  // from the server's does not fail, it silently widens the fill to the
  // whole column against the user's metered key.
  const body: Record<string, unknown> = {};
  if (opts.max_row_count !== undefined) body.max_row_count = opts.max_row_count;
  return fillResult(
    await http.post(
      apiRoutes.sheets.columnFill(id, columnKey),
      TolerantFillRunWireSchema,
      Object.keys(body).length > 0 ? body : undefined,
    ),
  );
}

/** The agent filling a column, read from the column: saved agents too
 * (`saved` says which), so the column can show what fills it. */
export async function getColumnAgent(id: string, columnKey: string): Promise<ApiResult<ColumnAgentWire>> {
  return http.get(apiRoutes.sheets.columnAgent(id, columnKey), ColumnAgentWireSchema);
}

/** Edit the column's OWN agent from the column: the whole config is
 * written. A saved agent refuses (409 agent_saved; the builder edits
 * it), a changed output set refuses (409 agent_outputs_in_use), and a
 * model that cannot run refuses (400 model_unrunnable), each as the
 * server's verbatim detail plus code. A fill reads its agent live, so
 * the edit reaches a running fill's next row. */
export async function updateColumnAgent(
  id: string,
  columnKey: string,
  config: AgentConfig,
): Promise<ApiResult<ColumnAgentWire>> {
  return http.patch(apiRoutes.sheets.columnAgent(id, columnKey), ColumnAgentWireSchema, config);
}


/** One fill envelope, status narrowed after a tolerant parse. */
function fillResult(res: ApiResult<z.infer<typeof TolerantFillRunWireSchema>>): ApiResult<FillRunWire> {
  if (res.status !== "ok") return res;
  return { ...res, data: { ...res.data, status: knownStatus(res.data.status) } };
}

/** One keyset page of the list's LIVE fill runs, newest first, plus
 * the per-column summaries (totals, the newest run's status, and its
 * error when it failed: the terminal story lives there, not on the
 * runs list). */
export async function getFills(id: string, after?: string): Promise<ApiResult<FillRunPage>> {
  const suffix = after ? `?after=${encodeURIComponent(after)}` : "";
  const res = await http.get(`${apiRoutes.sheets.fills(id)}${suffix}`, TolerantFillRunPageSchema);
  if (res.status !== "ok") return res;
  return {
    ...res,
    data: {
      ...res.data,
      runs: res.data.runs.map((run) => ({ ...run, status: knownStatus(run.status) })),
      columns: res.data.columns.map((column) => ({ ...column, current_status: knownSummaryStatus(column.current_status) })),
    },
  };
}

/** Stop a live fill; an already-terminal run no-ops. Returns the run
 * as the server now holds it. */
export async function postFillCancel(id: string, runId: string): Promise<ApiResult<FillRunWire>> {
  return fillResult(await http.post(apiRoutes.sheets.fillCancel(id, runId), TolerantFillRunWireSchema));
}

// The Send webhook column's Test: the server builds a sample digest
// from the given row and the caller's (editable) values for the payload
// columns, sends it signed to the destination, and answers with the
// delivery whatever the receiver did.
export type WebhookColumnTestBody = {
  destination_id: string;
  wait_keys: string[];
  payload_keys: string[];
  row_id: string;
  cells: Record<string, string>;
  /** The column, once it exists: the digest is then scoped to its node. */
  key?: string;
};
// The refusal codes the drawer acts on (lists.constants
// WebhookColumnErrorCode): a vanished row re-reads the rows, a vanished
// destination re-fetches the roster. The column codes render through
// their verbatim detail alone; the pickers make them unreachable.
export const WEBHOOK_ROW_UNKNOWN_CODE = "row_unknown";
export const WEBHOOK_DESTINATION_UNKNOWN_CODE = "destination_unknown";

// The envelope comes back for DISPLAY (the sheet shows the body the
// receiver got), never branched on, so it is read as plain JSON: a
// strict parse would turn a future envelope type into a failed test.
export type WebhookEnvelopeJson = Record<string, unknown>;
export type WebhookColumnTestResult = { delivery: RenderableDelivery; envelope: WebhookEnvelopeJson };

const TolerantWebhookColumnTestResponseSchema = WebhookColumnTestResponseSchema.extend({
  delivery: TolerantWebhookDeliveryWireSchema,
  envelope: z.record(z.string(), z.unknown()),
});

export async function postColumnWebhookTest(
  id: string,
  body: WebhookColumnTestBody,
): Promise<ApiResult<WebhookColumnTestResult>> {
  return http.post(apiRoutes.sheets.columnWebhookTest(id), TolerantWebhookColumnTestResponseSchema, body);
}

// The persisted column. Its cadence is a CHOICE off the contract (the
// presets and the default), never a retyped number; `key` on a test or
// preview scopes it to an existing column.
export const WEBHOOK_CADENCE_SECONDS: readonly number[] = WIRE_CONSTANTS.WEBHOOK_CADENCE_SECONDS;
export const DEFAULT_WEBHOOK_CADENCE_SECONDS: number = WIRE_CONSTANTS.DEFAULT_WEBHOOK_CADENCE_SECONDS;
// Refusal codes the sheet branches on: deleting an AI column a webhook
// waits on (409, rendered at the confirm tier), and the name field's
// own refusals on add.
export const COLUMN_WAITED_ON_CODE = "column_waited_on";
export const COLUMN_EXISTS_CODE = "column_exists";
export const WEBHOOK_COLUMN_UNKNOWN_CODE = "column_unknown";
export const WEBHOOK_COLUMN_NOT_AI_CODE = "column_not_ai";

export type WebhookColumnConfig = {
  destination_id: string;
  wait_keys: string[];
  payload_keys: string[];
  interval_seconds: number;
};
export type WebhookColumnBody = WebhookColumnConfig & { label: string };
export type WebhookColumnPatchBody = WebhookColumnConfig & { enabled: boolean };
export type WebhookColumnPreview = { envelope: WebhookEnvelopeJson };

const TolerantWebhookColumnPreviewResponseSchema = WebhookColumnPreviewResponseSchema.extend({
  envelope: z.record(z.string(), z.unknown()),
});

/** Add a webhook column; the 201 body IS the list detail, the shape every columns write returns. */
export async function postColumnWebhook(id: string, body: WebhookColumnBody): Promise<ApiResult<SheetDetail>> {
  return http.post(apiRoutes.sheets.columnWebhook(id), TolerantSheetDetailSchema, body);
}

export async function getColumnWebhook(id: string, key: string): Promise<ApiResult<WebhookColumnConfigWire>> {
  return http.get(apiRoutes.sheets.columnWebhookConfig(id, key), WebhookColumnConfigWireSchema);
}

/** The whole config, rewritten. */
export async function updateColumnWebhook(
  id: string,
  key: string,
  body: WebhookColumnPatchBody,
): Promise<ApiResult<WebhookColumnConfigWire>> {
  return http.patch(apiRoutes.sheets.columnWebhookConfig(id, key), WebhookColumnConfigWireSchema, body);
}

/** The envelope a test of this body would carry, rendered by the server
 * and sent nowhere; read as plain JSON like the test's. */
export async function postColumnWebhookPreview(
  id: string,
  body: WebhookColumnTestBody,
): Promise<ApiResult<WebhookColumnPreview>> {
  return http.post(apiRoutes.sheets.columnWebhookPreview(id), TolerantWebhookColumnPreviewResponseSchema, body);
}

export type { IngestColumn, IngestSchema };

// The server owns the type enum, so the read is tolerant like the
// sheet's: a type this bundle has not heard of renders as text.
const KNOWN_INGEST_TYPES = new Set<string>(IngestColumnSchema.shape.type.options);
export const TolerantIngestSchemaSchema = z.object({
  columns: z.array(
    z.object({
      key: z.string(),
      label: z.string(),
      type: z.string().transform((type) => (KNOWN_INGEST_TYPES.has(type) ? type : "text") as ColumnType),
    }),
  ),
});

/** The push schema: the columns a machine push may set on this sheet,
 * with the keys its rows are keyed on. System-filled columns are absent. */
export async function fetchIngestSchema(id: string): Promise<ApiResult<IngestSchema>> {
  return http.get(apiRoutes.sheets.ingest(id), TolerantIngestSchemaSchema);
}
