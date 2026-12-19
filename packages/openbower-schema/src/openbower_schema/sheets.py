"""Sheets wire shapes shared by the backend and the web client.

A sheet is content-agnostic: columns (a typed display schema) and
rows (data keyed by column keys). Nothing here references companies;
company behavior interprets a chosen column's values at use time.
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

# A CLOSED union on purpose: codegen emits a zod enum, so the contract
# names every type (a client reading a newer server's columns maps a type
# it has not heard of to text). Types drive rendering and gate landing:
# the shape-ruled ones (cell_types) refuse a value that does not fit and
# store the one that does in its canonical form.
ColumnType = Literal["text", "number", "currency", "date", "datetime", "url", "email", "checkbox"]
# The types as DATA (the SEARCH_PROVIDER_CHOICES idiom), and the type
# an unrecognized declaration coerces to: shared vocabulary both apps
# read off the contract instead of a sibling app's enum.
COLUMN_TYPE_CHOICES: tuple[str, ...] = get_args(ColumnType)
DEFAULT_COLUMN_TYPE: ColumnType = "text"
# One cell value's bound (binary): storage clamps at it, so a client
# may rely on never receiving more.
CELL_MAX_LENGTH = 65_536

SheetOrigin = Literal["csv", "manual"]
SheetKind = Literal["standard", "log"]

# Wire bounds on the contract (binary). The agents domain DERIVES its
# output bounds from these: an output becomes a column when a fill
# maps it onto a sheet, and a wider bound there would truncate
# persisted data at the seam.
COLUMN_KEY_MAX_LENGTH = 40
# The grammar a column key satisfies (what derive_column_key produces
# and what every request naming a key is held to).
COLUMN_KEY_GRAMMAR = r"^[a-z0-9_]+$"
COLUMN_LABEL_MAX_LENGTH = 80
# The columns a sheet holds at most (the server refuses one more; a form
# declaring columns stops here).
MAX_SHEET_COLUMNS = 70
# The rows one many-row cells write may name (a pasted block, a cleared
# range): one transaction holds every row's lock, so it is bounded, and a
# client says so before sending rather than splitting a gesture (binary).
MAX_ROWS_PER_CELLS_WRITE = 1024
# A sheet's label (and so a signal's name) at most this long.
SHEET_LABEL_MAX_LENGTH = 120
# Column keys that would shadow a literal route under `columns/` (the AI and
# webhook add collections): refused at every key claim, and checked by a
# form that declares columns.
RESERVED_COLUMN_KEYS: frozenset[str] = frozenset({"ai", "webhook"})


def derive_column_key(label: str, *, key: str = "") -> str:
    """THE label-to-key derivation, for every path that puts a column
    on a sheet: a CSV header, a blank column add, a custom signal's
    declared columns, an agent output a fill maps down. It lives on the CONTRACT because a fill decides
    what an output key MEANS by matching it against the sheet's keys,
    so a second derivation anywhere does not produce a second key, it
    changes which column an output is judged against. What that match
    then does is fill admission's resolve_columns rule, stated there
    and nowhere else. The web mirrors this one function
    (_components/column-key.ts)."""
    return re.sub(r"[^a-z0-9]+", "_", (key or label).lower()).strip("_")[:COLUMN_KEY_MAX_LENGTH]


class ColumnBase(BaseModel):
    """What every column has, whichever kind it is. Never a column on
    its own: the kinds below are the members, and a reader narrows on
    their `kind`. Every member extends this and only ADDS: a client that
    has never heard of a kind still renders its key, label, and type,
    and the shared bounds the client projects come off one member. A
    member that drops or retypes one of these breaks every older
    bundle. Frozen, so a column is typed at construction and a writer
    replaces rather than mutates (a stored instance can be shared)."""

    model_config = ConfigDict(frozen=True)

    key: str = Field(max_length=COLUMN_KEY_MAX_LENGTH, description="Stable snake_case key; row data dicts key on it.")
    label: str = Field(
        max_length=COLUMN_LABEL_MAX_LENGTH, description="Display label, as the user (or the CSV header) wrote it."
    )
    type: ColumnType = Field(
        description="The value's type: drives rendering, and number, currency, date, datetime and checkbox "
        "carry shape rules every write runs."
    )
    immutable: bool = Field(
        default=False,
        description="Its values arrive with the row and are never edited by a person (a log's base columns). "
        "Any kind may carry it: the kind says who fills a column, this says a person never does.",
    )


class PlainColumn(ColumnBase):
    """A column the user or an import fills by hand."""

    kind: Literal["plain"] = "plain"


class WorkflowColumn(ColumnBase):
    """A column kind backed by the sheet's workflow: a node on one of
    its paths fills the cells, and arriving rows (an import, a push)
    never carry one, since its value and its record land together. Never a
    column on its own, like ColumnBase: the kinds below are the
    members. `node_id` is declared HERE and nowhere else, so a kind
    gets a node only by extending this, and a reader asks
    isinstance(column, WorkflowColumn) rather than listing kinds."""

    node_id: str = Field(description="The workflow node whose runs write this column's cells.")


class AiColumn(WorkflowColumn):
    """A column an agent fills. The column binds to the NODE that fills
    it; the agent, and its ephemeral-vs-roster custody, hangs off the
    node, so editing what fills a column goes through the column,
    never this id."""

    kind: Literal["ai"] = "ai"
    current_fill_id: str = Field(
        default="",
        description="The fill run that speaks for this column, stored here when it opens and "
        "served back as ColumnFillSummary.current_fill_id: the tracker follows THIS run, never "
        'the newest by time; "" when the column has never run.',
    )


class WebhookColumn(WorkflowColumn):
    """A Send webhook column. It IS the second node of its own path
    (the wait node before it names the paths it waits on); the
    column holds no row data, its cells show delivery state."""

    # The inherited `type` rides on every kind so the base projection
    # holds; a webhook column's is never read.
    kind: Literal["webhook"] = "webhook"


# A column is exactly ONE of these by construction: the union is
# discriminated on `kind`, so nothing has to rule out a column that is
# two things at once, and a stored column with no kind is refused
# rather than guessed. A PEP 695 alias rather than a plain one so
# pydantic emits the union as a NAMED definition (the client gets one
# SheetColumn schema to narrow on) and the discriminator travels with
# the type into every TypeAdapter that parses it. The vocabulary is
# CLOSED on purpose, unlike the node-kind registry: the client renders
# per kind, so a new kind is a client change, not a roster entry;
# until that change ships, a client reads an unheard-of kind off the
# base fields alone and claims nothing else for it.
type SheetColumn = Annotated[
    PlainColumn | AiColumn | WebhookColumn,
    Field(
        discriminator="kind",
        description="One column, exactly one kind: plain (hand-filled), ai (an agent's node fills it), "
        "or webhook (a Send webhook column). Narrow on `kind`.",
    ),
]


class IngestColumn(BaseModel):
    """One column of the push schema: the key a row dict keys on and the
    value's type. Only the columns a producer OWNS appear: a column the
    system fills is written with its own record of what filled it, and
    a push writes rows alone, so such a column is absent here, and a
    cell sent under its key is skipped and named in the receipt."""

    key: str = Field(max_length=COLUMN_KEY_MAX_LENGTH, description="Row data dicts key on this.")
    label: str = Field(max_length=COLUMN_LABEL_MAX_LENGTH, description="Display label.")
    type: ColumnType = Field(
        description="The value's type: drives rendering, and the push is refused (400) when a sent "
        "value does not satisfy it (number, currency, date, datetime, and checkbox carry shape rules), so send values "
        "of this type."
    )


class IngestSchema(BaseModel):
    """The pushable row shape for POST /v1/sheets/{id}/ingest: a row's
    cells are keyed by these columns' keys, each value validated against
    the column's type on append. A row is an envelope,
    {external_id?, cells}, or a plain map of cells; a row whose
    external_id the sheet already holds is skipped. These are the columns a
    producer owns; the ones the system fills are not here, because their
    values arrive with the record of what filled them. A cell keyed to
    anything not here is skipped and named in the receipt
    (`skipped_columns`), and the row's other cells land. A client builds
    a push off this without guessing keys."""

    columns: list[IngestColumn] = Field(
        default=[], description="Columns of the push schema, in display order; the ones a producer owns."
    )


class FolderSummary(BaseModel):
    """A flat, account-scoped bucket for sheets (taxonomy, not behavior)."""

    id: str
    label: str
    sheet_count: int = Field(description="Server-side count; consent copy must not trust loaded pages.")
    created_at: str
    updated_at: str


class FoldersList(BaseModel):
    items: list[FolderSummary]


class SheetSummary(BaseModel):
    """One sheet as the index shows it (and the create response)."""

    id: str
    label: str
    kind: SheetKind = Field(
        description="standard: rows sit where people put them. log: rows arrive over time, newest first."
    )
    folder_id: str = Field(default="", description="The containing folder; empty = loose at the root.")
    columns: list[SheetColumn] = Field(default=[], description="Display order.")
    origin: SheetOrigin = Field(description="How the sheet came to exist.")
    origin_ref: str = Field(
        default="", description="A reference to what the sheet was made from, when its origin has one."
    )
    row_count: int = Field(description="Total rows (the sheet may page far beyond one response).")
    autofill: bool = Field(
        default=True,
        description="Whether rows arriving start the sheet's entry actions; off, they land blank until a fill.",
    )
    created_at: str
    updated_at: str


class SheetDetail(SheetSummary):
    """One sheet as it opens: the summary plus what only the
    open sheet needs from its workflow. The detail door (GET and PATCH)
    and every write to the columns array (add, AI create, webhook
    create, rename, reorder, delete) answer with this; a column's own
    config doors (prompt, webhook config) answer their config, and the
    index, sheet create and CSV import stay on the summary and read no
    workflow."""

    entry_action_ids: list[str] = Field(
        description="The sheet's entry actions: the workflow nodes an arriving row starts, each the "
        "action right behind its path's entry marker. A column whose node_id is here is one a "
        "fill may start at. Derived from the sheet's paths on every read, never stored.",
    )


# The per-cell state the rows page ships. `pending` is the ONE
# non-terminal value (it is the queue state, and drives the shimmer);
# the rest are terminal. `filled` travels ONLY when the run that
# filled the cell had a degraded tool (the `tools` map beside it says
# which), so the value can carry its mark; a value with no entry at
# all IS filled and clean. Not-attempted is likewise the ABSENCE of
# any entry (rows past the fill's cutoff, or no fill at all), never an
# enum value.
WireCellState = Literal[
    "pending",
    "filled",
    "no_evidence",
    # The model spent its request/tool budget without producing an
    # answer: the model's own verdict, so the sheet shows a quiet word
    # rather than a warning.
    "no_answer",
    # An answer arrived but the model's own confidence did not clear the
    # floor: a quiet word, the answer beside it as `unconfirmed`.
    "unverified",
    "unparseable",
    "type_mismatch",
    "model_error",
    "transient",
    # A tool's door did not serve this row. The SHEET keys on the base
    # code only (which tool, and the tool's own code, ride `tools`):
    # not configured is written at once; unavailable (rate limited,
    # unreachable, or erroring past the row's retries) parks first and
    # lands after the attempt cap. Either way the row was attempted, and
    # no fill re-asks it.
    "tool_not_configured",
    "tool_unavailable",
    # A Send webhook column's cell (the column holds no value): the
    # row's digest delivered, or its last send gave up (the delivery
    # log says why). While a send is owed the cell is `pending`, off
    # the open run, exactly as an agent cell is.
    "sent",
    "failed",
]


class CellStateWire(BaseModel):
    """One AI cell's state and the tool statuses of the run that wrote
    it: `tools` is tool -> status code (a base ToolStatus code or the
    tool's own; "open" for a tool that served), empty for a pending
    cell or a run before tools reported statuses. The client resolves
    copy by (tool, code) and tolerates a code it has not heard of."""

    state: WireCellState
    # A literal default, not default_factory: only the literal reaches
    # the JSON schema, so the generated client parses an entry without
    # the key instead of refusing it.
    tools: dict[str, str] = {}
    unconfirmed: str = Field(
        default="",
        description="An unverified cell's answer, the one its run scored below the confidence floor: "
        "shown, never a value (`data` stays blank until a person uses it). Empty otherwise.",
    )


# How sure the model was of an answer, as a person reads it. A level
# describes the score, never whether the answer landed: that verdict
# is the cell's state, given once when its run settled.
ConfidenceLevel = Literal["very_high", "high", "medium", "low", "very_low"]
CONFIDENCE_LEVELS: tuple[ConfidenceLevel, ...] = get_args(ConfidenceLevel)


class CellDetailWire(BaseModel):
    """What a cell's record says about it, read when a person opens the
    cell: its state and, when an agent settled it, how sure the model
    was and why. The answer itself is the row's (or the state's
    `unconfirmed`), never repeated here."""

    state: WireCellState | None = Field(
        default=None, description="The cell's state; null for a cell no writer has reached."
    )
    level: ConfidenceLevel | None = None
    reason: str = Field(default="", description="The model's own account of the evidence behind the answer.")


class SheetRowWire(BaseModel):
    """A row in SHEET ORDER: the page's array order is the order, and a
    row number is whatever the renderer counts. Nothing about order
    rides the row itself (the server keeps a rank a move rewrites on
    one row; a client never needs it)."""

    id: str
    created_at: str = Field(description="When the row arrived (a log's Logged time).")
    data: dict[str, str] = Field(default={}, description="Cell values keyed by column key.")
    states: dict[str, CellStateWire] = Field(
        default={},
        description="Cell states keyed by column key, for every node column (AI and Send webhook "
        "alike): every cell without a value, plus filled cells whose run had a degraded tool. "
        "Slim on absences by contract, so a long-filled sheet carries almost nothing here. A "
        "value in `data` with no entry here IS filled and clean; never-attempted (an AI cell no "
        "fill reached, a webhook cell whose row was never due) is likewise an absence.",
    )


class SheetRowsPage(BaseModel):
    items: list[SheetRowWire]
    next_cursor: str | None = Field(
        default=None,
        description="An opaque cursor for the next page when more rows exist: hand it back as ?after= "
        "verbatim (it carries what the server needs to continue; nothing about it is for the client "
        "to read).",
    )


class SheetsPage(BaseModel):
    """A page of the sheets index, newest first: every kind, or one with
    `?kind=` (a push lands only in a `standard` sheet)."""

    items: list[SheetSummary]
    next_cursor: str | None = Field(default=None, description="The last id when more sheets exist.")


class RowsAdded(BaseModel):
    """The manual-append receipt: the rows made, in sheet order with
    their states (an AI cell reads pending once the arrival opened its
    run), so a sheet that added them shows them without a re-read."""

    added: int
    row_count: int
    rows: list[SheetRowWire]


class SkippedCellWire(BaseModel):
    """A cell a many-row write skipped: its value is outside the
    column's type; `detail` is the server's sentence for it."""

    row_id: str
    column_key: str
    detail: str


class RowsCellsSet(BaseModel):
    """The many-row cells write receipt: the rows written, as they now
    read with their states and in the order asked, so the sheet swaps
    them in without a re-read; the cells skipped for their type; and the rows that were
    gone by the time the write landed."""

    rows: list[SheetRowWire]
    skipped: list[SkippedCellWire]
    missing: list[str]


class RowsDeleted(BaseModel):
    """The rows-delete receipt: how many went, and the sheet's count
    after, so the caller's footer moves without a re-read."""

    deleted: int
    row_count: int


class IngestAccepted(BaseModel):
    """The webhook accept receipt. Rows are accepted for asynchronous
    append, not applied on the response; `request_id` correlates them."""

    request_id: str = Field(description="The push's idempotency key (caller-supplied, else a minted ULID).")
    accepted: int = Field(description="Number of rows accepted.")
    skipped_columns: list[str] = Field(
        description="Keys the push carried that match no column it may fill (deleted, never there, or filled by a "
        "workflow), each once, sorted. Their cells were skipped and the rows' other cells accepted; empty when every "
        "cell was placed."
    )


class ImportResult(BaseModel):
    """What a CSV upload produced."""

    sheet: SheetSummary
    rows: int = Field(description="Rows imported.")
    skipped: int = Field(description="Blank lines and rows wider than the header, not imported.")
