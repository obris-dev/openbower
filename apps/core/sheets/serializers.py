"""Request validation + wire builders for /v1/sheets and /v1/runs.
Wire dicts mirror
the schema package's models one-to-one (the web types against those)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Any

from rest_framework import serializers

from agents.serializers import AgentConfigRequest
from jobs.models import Job
from openbower_schema.fills import CellRunResult
from openbower_schema.fills import FillRunWire as WireFillRun
from openbower_schema.runs import NodeRunWire as WireNodeRun
from openbower_schema.sheets import CellStateWire, IngestColumn, WorkflowColumn
from openbower_schema.sheets import FolderSummary as WireFolderSummary
from openbower_schema.sheets import IngestSchema as WireIngestSchema
from openbower_schema.sheets import SheetDetail as WireSheetDetail
from openbower_schema.sheets import SheetRowWire as WireSheetRow
from openbower_schema.sheets import SheetSummary as WireSheetSummary

from .constants import (
    COLUMN_KEY_GRAMMAR,
    COLUMN_KEY_MAX_LENGTH,
    COLUMN_LABEL_MAX_LENGTH,
    DEFAULT_WEBHOOK_CADENCE_SECONDS,
    EXTERNAL_ID_MAX_LENGTH,
    LABEL_MAX_LENGTH,
    MAX_INGEST_EVENT_ID_LENGTH,
    MAX_INGEST_PROBLEMS,
    MAX_ROW_IDS_PER_DELETE,
    MAX_ROWS_PER_ADD,
    MAX_ROWS_PER_CELLS_WRITE,
    MAX_SHEET_COLUMNS,
    MAX_SHEET_ROWS,
    ColumnType,
)
from .models import Folder, NodeRun, Sheet, SheetRow
from .rows import ENVELOPE_CELLS, ENVELOPE_EXTERNAL_ID, ENVELOPE_KEYS, IncomingRow, is_envelope
from .services.workflows import WorkflowService

if TYPE_CHECKING:
    from .services.fills import FillReadout


class ColumnDef(serializers.Serializer):
    key = serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH)
    label = serializers.CharField(max_length=COLUMN_LABEL_MAX_LENGTH)
    type = serializers.ChoiceField(choices=[t.value for t in ColumnType])


class SheetCreateRequest(serializers.Serializer):
    label = serializers.CharField(max_length=LABEL_MAX_LENGTH)
    columns = ColumnDef(many=True, required=False, max_length=MAX_SHEET_COLUMNS, default=list)

    def validate_columns(self, value: list[dict]) -> list[dict]:
        keys = [c["key"] for c in value]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("column keys must be unique")
        return value


class SheetPatchRequest(serializers.Serializer):
    """Rename, move and/or switch autofill; at least one field must be
    present."""

    label = serializers.CharField(max_length=LABEL_MAX_LENGTH, required=False)
    folder_id = serializers.CharField(max_length=26, required=False, allow_blank=True)
    autofill = serializers.BooleanField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not attrs:
            raise serializers.ValidationError("nothing to change")
        return attrs


class RowsAddRequest(serializers.Serializer):
    """Manual append. Cell values are strings, enforced at the boundary: one
    non-string cell would fail the wire schema on every later read,
    bricking the sheet with no repair path."""

    # No per-cell max_length: an oversize cell is authored input and
    # CLAMPS in SheetService.add_rows (rejecting would fail a whole
    # batch over one long value).
    rows = serializers.ListField(
        child=serializers.DictField(child=serializers.CharField(allow_blank=True, trim_whitespace=False)),
        min_length=1,
        max_length=MAX_ROWS_PER_ADD,
    )


class RowsDeleteRequest(serializers.Serializer):
    """A rows delete: the rows named (`row_ids`), or every row but the
    ones named (`all` with `keep`). One of the two, never both or
    neither. Ids are checked for length only; one the sheet lacks
    deletes nothing, and the receipt says how many went. The lists are
    bounded by the sheet's own row bound, which a selection cannot
    exceed."""

    row_ids = serializers.ListField(
        child=serializers.CharField(max_length=26), min_length=1, max_length=MAX_ROW_IDS_PER_DELETE, required=False
    )
    all = serializers.BooleanField(required=False, default=False)
    keep = serializers.ListField(
        child=serializers.CharField(max_length=26), max_length=MAX_ROW_IDS_PER_DELETE, required=False
    )

    def validate(self, attrs: dict) -> dict:
        named = "row_ids" in attrs
        if named == bool(attrs["all"]):
            raise serializers.ValidationError("Name the rows to delete, or all rows.")
        if "keep" in attrs and not attrs["all"]:
            raise serializers.ValidationError("keep goes with all.")
        return attrs


class RowCellsPatchRequest(serializers.Serializer):
    """A person setting cells on one row: column key to value, at least
    one. Values are strings at the boundary for the append's reason; a
    blank clears its cell (the operation's rule), and an oversize value
    clamps at the writer rather than failing here."""

    data = serializers.DictField(
        child=serializers.CharField(allow_blank=True, trim_whitespace=False), allow_empty=False
    )


class RowCellsItem(RowCellsPatchRequest):
    """One row of a many-row cells write: its id and its cells."""

    row_id = serializers.CharField(max_length=26)


class RowsCellsPatchRequest(serializers.Serializer):
    """A person setting cells on many rows at once (a pasted block, a
    cleared range), each row once. Bounded: one transaction holds every
    named row's lock."""

    rows = RowCellsItem(many=True, allow_empty=False, max_length=MAX_ROWS_PER_CELLS_WRITE)

    def validate_rows(self, rows: list[dict]) -> list[dict]:
        ids = [row["row_id"] for row in rows]
        if len(set(ids)) != len(ids):
            raise serializers.ValidationError("Name each row once.")
        return rows


class IngestRequest(serializers.Serializer):
    """A webhook push: rows plus an OPTIONAL caller-supplied idempotency key.
    Absent -> the endpoint mints a ULID; present -> used verbatim (a blank
    key is a client bug, rejected). No per-cell max_length on the field:
    the per-cell clamp is not the serializer's job, it rides the shared
    cells_for_storage the POST runs before publishing (so the bus carries
    the clamped, stored form, not a raw oversized cell) and add_rows runs
    again on append. The whole message is bounded by the bus message
    limit when it is encoded (sheets.ingest.events.encode_event)."""

    # Each row is either a plain map of cells or an envelope,
    # {external_id?, cells}; validate_ingest_rows reads which, per row.
    rows = serializers.ListField(child=serializers.DictField(), min_length=1, max_length=MAX_ROWS_PER_ADD)
    # The push's idempotency key: a retried request with the same one lands
    # once. Taken VERBATIM (trim_whitespace=False): stripping would mutate a
    # key the caller dedupes on. Below the wire it is the bus event's id.
    request_id = serializers.CharField(
        required=False, allow_blank=False, max_length=MAX_INGEST_EVENT_ID_LENGTH, trim_whitespace=False
    )


class FolderRequest(serializers.Serializer):
    label = serializers.CharField(max_length=LABEL_MAX_LENGTH)


class AiColumnRequest(serializers.Serializer):
    """POST /v1/sheets/{id}/columns/ai: the quick tab sends `config`
    (validated through the agents app's shared serializer, never
    retyped), the other tab sends `agent_id`; exactly one of the two.
    No column label rides the request: the OUTPUTS are the columns
    (each output's key and label name what its cells land under). No
    scope either: this creates the columns, and filling them is the
    column's own request (POST .../columns/{key}/fill)."""

    config = AgentConfigRequest(required=False)
    agent_id = serializers.CharField(required=False, allow_blank=True, default="", max_length=26)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if (attrs.get("config") is not None) == bool(attrs.get("agent_id")):
            raise serializers.ValidationError("exactly one of config or agent_id is required")
        return attrs


class PreviewRunRequest(serializers.Serializer):
    """POST /v1/runs/preview: a drafted config plus ONE inline row, the
    preview's hand-fed values. SHAPE only: the preview bounds are refused
    by the service (never truncated), so the refusal rides the
    {error, detail} envelope instead of DRF's field shape, which the
    client cannot read."""

    config = AgentConfigRequest()
    # trim_whitespace=False: the preview's whole value is fidelity to
    # what a fill would run, so a hand-fed value must reach the model
    # exactly as typed, never silently stripped.
    row = serializers.DictField(child=serializers.CharField(allow_blank=True, trim_whitespace=False))


class ColumnFillRequest(serializers.Serializer):
    """POST /v1/sheets/{id}/columns/{key}/fill: the column names
    everything except the optional scope, so the body carries at most
    `max_row_count` (the first N rows owed a run; absent = all)."""

    max_row_count = serializers.IntegerField(required=False, default=0, min_value=1, max_value=MAX_SHEET_ROWS)


class ColumnRenameRequest(serializers.Serializer):
    """PATCH /v1/sheets/{id}/columns/{key}: the label, and only the
    label. The key is the path, not a field, because it never moves."""

    label = serializers.CharField(max_length=COLUMN_LABEL_MAX_LENGTH)


class ColumnOrderRequest(serializers.Serializer):
    """PATCH /v1/sheets/{id}/column-order: the full ordered key list.

    The WHOLE order, not a move instruction, because the server has to
    check the set is unchanged and a move (from, to) cannot be checked
    against anything: it would apply to whatever the sheet happens to
    hold now, which is the stale-client case this endpoint refuses."""

    keys = serializers.ListField(
        # The SHAPE a column key can have, the same expression
        # ColumnDef pins: a key outside it names no column that could
        # ever exist, so it is a malformed request and not a sheet that
        # moved. Without it such a key reaches the stale check and gets
        # told to try again, which can never work.
        child=serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH),
        min_length=1,
        max_length=MAX_SHEET_COLUMNS,
    )


class ColumnAddRequest(serializers.Serializer):
    """POST /v1/sheets/{id}/columns: one BLANK column. The key is not a
    field; it derives server-side from the label, by the one derivation
    rule fills also use, so an output whose label reads the same lands
    on this key and refuses rather than writing here."""

    label = serializers.CharField(max_length=COLUMN_LABEL_MAX_LENGTH)
    type = serializers.ChoiceField(choices=[t.value for t in ColumnType])


# Wire builders CONSTRUCT the contract models (never hand-assembled
# dicts): a field the contract gained but these forgot, or a wrong
# type, fails loudly here instead of drifting to the client's zod.


def sheet_wire(target: Sheet) -> dict[str, Any]:
    """One sheet as the index and the other sheet-returning doors show it:
    no workflow read."""
    return sheet_summary(target).model_dump()


def sheet_detail_wire(target: Sheet) -> dict[str, Any]:
    """One sheet as its sheet holds it: the summary plus its entry actions
    (where a fill may start), read for this sheet alone."""
    workflows = WorkflowService(account_id=target.account_id)
    actions = workflows.entry_action_ids(str(target.id))
    summary = sheet_summary(target)
    fields = summary.model_dump()
    detail = WireSheetDetail(**fields, entry_action_ids=actions)
    return detail.model_dump()


def sheet_summary(target: Sheet) -> WireSheetSummary:
    return WireSheetSummary(
        id=str(target.id),
        label=target.label,
        kind=target.kind,
        folder_id=target.folder_id,
        columns=target.columns,
        origin=target.origin,
        origin_ref=target.origin_ref,
        row_count=target.row_count,
        autofill=target.autofill,
        created_at=target.created_at.isoformat(),
        updated_at=target.updated_at.isoformat(),
    )


def ingest_schema_wire(target: Sheet) -> dict[str, Any]:
    """The push schema: the columns a producer may send, which are the
    ones no workflow fills. A workflow column's value and its recorded
    truth are written together by the landing, and a push writes
    rows alone, so it is neither listed here nor accepted below: a
    producer that sent one would store a value no barrier ever
    completes for."""
    columns = [
        IngestColumn(key=column.key, label=column.label, type=column.type)
        for column in target.columns
        if not isinstance(column, WorkflowColumn)
    ]
    return WireIngestSchema(columns=columns).model_dump()


# The person's add reads a cell through this same field (RowsAddRequest's
# child), so a pushed cell meets the same rules: text, or a number read as
# its digits, and never a NUL or a lone surrogate, which the database refuses
# only after the push was accepted.
_CELL_FIELD = serializers.CharField(allow_blank=True, trim_whitespace=False)
# Compared verbatim, like the envelope's request_id.
_EXTERNAL_ID_FIELD = serializers.CharField(max_length=EXTERNAL_ID_MAX_LENGTH, trim_whitespace=False)


def _field_value(field: serializers.CharField, value: object) -> tuple[str, str]:
    """(value, refusal) through a DRF field: the refusal is blank when the
    value passes."""
    try:
        return field.run_validation(value), ""
    except serializers.ValidationError as e:
        return "", " ".join(str(message) for message in e.detail)


def _cell_text(raw: object) -> object:
    """A JSON boolean as the text a checkbox stores, as a JSON number
    already passes as its digits. Checked before any number: Python's
    bool is an int, and CharField refuses a bool outright."""
    if isinstance(raw, bool):
        return "true" if raw else "false"
    return raw


def _unwrap_row(index: int, given: dict[str, Any]) -> tuple[list[str], IncomingRow]:
    """One pushed row as (problems, row): an envelope's cells and id, or a
    plain row's cells with no id."""
    problems: list[str] = []
    envelope = is_envelope(given)
    raw_cells: dict[str, Any] = given[ENVELOPE_CELLS] if envelope else given
    external_id = ""
    if envelope:
        problems.extend(
            f"row {index}: unknown field {key!r} (a row is {{external_id?, cells}})"
            for key in given
            if key not in ENVELOPE_KEYS
        )
        # A null id is a sender writing an optional field it has no value
        # for: the row has no id, as if the key were left out.
        if given.get(ENVELOPE_EXTERNAL_ID) is not None:
            value, refusal = _field_value(_EXTERNAL_ID_FIELD, given[ENVELOPE_EXTERNAL_ID])
            if refusal:
                problems.append(f"row {index}: external_id: {refusal}")
            elif not value.strip():
                problems.append(f"row {index}: external_id must be non-blank text; leave it out or name the row")
            else:
                external_id = value
    cells: dict[str, str] = {}
    for key, raw in raw_cells.items():
        text = _cell_text(raw)
        value, refusal = _field_value(_CELL_FIELD, text)
        if refusal:
            problems.append(f"row {index}: column {key!r}: {refusal}")
        else:
            cells[key] = value
    return problems, IncomingRow(cells=cells, external_id=external_id)


def validate_ingest_rows(target: Sheet, rows: list[dict[str, Any]]) -> tuple[list[str], list[IncomingRow]]:
    """Validate a push against the sheet's columns BEFORE it is accepted,
    so a malformed push is refused up front (a 400 the producer can fix)
    rather than stored as sent. Returns (problems, storable_rows): each
    problem is one line (row index plus cause, an unknown key or a value
    the column's type refuses), and when problems is EMPTY the storable
    rows are what to publish, each carrying its sender's external_id
    (blank for a row sent without one). A row is a plain map of cells, or
    an envelope {external_id?, cells}; an external_id is non-blank and
    bounded, and a push may repeat one (the append keeps the first). Cells
    run through the SAME cells_for_storage the writers use (normalize to
    the type's canonical form, then clamp), so the bus carries exactly
    what add_rows will store on append. A blank value is 'not provided',
    kept as-is; a workflow column's key is refused whatever its value, so
    a producer leaves one out entirely. Capped at MAX_INGEST_PROBLEMS."""
    from .services.sheets import cells_for_storage

    types = {column.key: column.type for column in target.columns if not isinstance(column, WorkflowColumn)}
    columns_to_record = {column.key for column in target.columns if isinstance(column, WorkflowColumn)}
    problems: list[str] = []
    storable_rows: list[IncomingRow] = []
    for index, given in enumerate(rows):
        shape_problems, row = _unwrap_row(index, given)
        problems.extend(shape_problems)
        storable, mismatches = cells_for_storage(types, row.cells, where="ingest")
        storable_rows.append(replace(row, cells=storable))
        # A workflow column EXISTS, so it is refused in its own words
        # rather than as an unknown key: it is filled through its own
        # path and takes no pushed value.
        problems.extend(
            f"row {index}: column {key!r} is filled for you and takes no pushed value"
            for key in row.cells
            if key in columns_to_record
        )
        problems.extend(
            f"row {index}: unknown column {key!r}"
            for key in row.cells
            if key not in types and key not in columns_to_record
        )
        problems.extend(f"row {index}: {mismatch}" for mismatch in mismatches)
        if len(problems) >= MAX_INGEST_PROBLEMS:
            return problems[:MAX_INGEST_PROBLEMS], storable_rows
    return problems, storable_rows


def folder_wire(folder: Folder, *, sheet_count: int) -> dict[str, Any]:
    # sheet_count is server truth: the web's folder-delete consent copy
    # counts on it, and loaded pages may not cover the folder.
    return WireFolderSummary(
        id=str(folder.id),
        label=folder.label,
        sheet_count=sheet_count,
        created_at=folder.created_at.isoformat(),
        updated_at=folder.updated_at.isoformat(),
    ).model_dump()


def node_run_wire(run: NodeRun, result: CellRunResult | None) -> dict[str, Any]:
    """One run by id (GET /v1/runs/{id}, and the preview's POST and cancel
    echoes): its status, its stored result once it finished with one,
    and its latest state change for the client's staleness read."""
    return WireNodeRun(
        id=str(run.id),
        status=run.status,
        result=result,
        heartbeat_at=(run.last_state_change_at or run.created_at).isoformat(),
        created_at=run.created_at.isoformat(),
    ).model_dump()


def row_wire(row: SheetRow, states: dict[str, CellStateWire] | None = None) -> dict[str, Any]:
    """A sheet row with its cell states (every node column's) beside its
    values. ONE shape rather than paged reads walking in lockstep,
    which was a client-side join carried over the network."""
    return WireSheetRow(
        id=str(row.id), created_at=row.created_at.isoformat(), data=row.data, states=states or {}
    ).model_dump()


def _fill_run_wire(fill: Job, progress: FillReadout) -> dict[str, Any]:
    # The fill is a JOB of kind fill: its consent is the payload, its
    # walk's cursor the progress, its lifecycle the job's. The wire's
    # five words derive from the job's status plus whether a run has
    # been claimed. Two-tier error: both legs travel together or not at
    # all (a code with no copy would leave the client nothing to render
    # verbatim), gated on the DOCUMENTED predicate exactly as the column
    # summary gates last_error: one fact, one rule, on every wire.
    # Counters, the heartbeat and the started flag DERIVE from the task
    # rows and cell states at read time (page_progress, the one reader,
    # passed in); nothing writes them onto the job.
    from .jobs.fill import FillJob
    from .services import fill_progress

    consent = FillJob.model_validate(fill.payload)
    cursor = FillJob.Progress.model_validate(fill.progress)
    status = fill_progress.status_of(fill, started=progress.started)
    error = fill_progress.error_of(fill.status, fill.error_code, fill.error)
    return WireFillRun(
        id=str(fill.id),
        sheet_id=fill.target_id,
        agent_id=consent.agent_id,
        status=status,
        column_keys=consent.column_keys,
        counters=progress.counters,
        target_row_count=cursor.targeted if cursor.targeted_at else consent.target_row_count,
        targeted_at=cursor.targeted_at.isoformat() if cursor.targeted_at else None,
        # A fill is always asked for by a user (admission enqueues it
        # attributed), so the job's user is never NULL here; authorization
        # stays account membership.
        started_by=fill.user_id or "",
        heartbeat_at=progress.heartbeat.isoformat(),
        error=error,
        created_at=fill.created_at.isoformat(),
        updated_at=fill.last_state_change_at.isoformat(),
    ).model_dump()


def fill_run_wire(fill: Job) -> dict[str, Any]:
    """ONE run's wire, for the echo paths (fill/cancel): the
    page's reader with one fill, so there is one derivation."""
    return fill_runs_wire([fill])[0]


def fill_runs_wire(fills: list[Job]) -> list[dict[str, Any]]:
    """A PAGE of runs' wires, paying a FIXED number of grouped reads for
    all of them (never per run, which would be a 3+4N walk on the
    four-second poll)."""
    from .services.fills import page_progress

    progress = page_progress(fills)
    return [_fill_run_wire(fill, progress[str(fill.id)]) for fill in fills]


class WebhookColumnTestRequest(serializers.Serializer):
    """POST /v1/sheets/{id}/columns/webhook/test: the destination, the
    columns the future column waits on, the columns it sends, the sample
    row, and the caller's values for the payload columns (the sample is
    editable). Cell values carry no length bound here: the service runs
    them through the one cell transform, so what is sent is what the
    sheet would hold."""

    destination_id = serializers.CharField(max_length=26)
    wait_keys = serializers.ListField(
        child=serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH),
        min_length=1,
        max_length=MAX_SHEET_COLUMNS,
    )
    payload_keys = serializers.ListField(
        child=serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH),
        min_length=1,
        max_length=MAX_SHEET_COLUMNS,
    )
    row_id = serializers.CharField(max_length=26)
    cells = serializers.DictField(child=serializers.CharField(allow_blank=True, trim_whitespace=False))
    # The column, once it exists: the digest is then scoped to its node.
    key = serializers.RegexField(
        COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH, required=False, allow_blank=True, default=""
    )

    def validate_wait_keys(self, value: list[str]) -> list[str]:
        return _unique_keys(value)

    def validate_payload_keys(self, value: list[str]) -> list[str]:
        return _unique_keys(value)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        # The sample is exactly the payload columns: the drawer always
        # sends every one, so a mismatch is a malformed request, not a
        # choice to fall back on.
        if set(attrs["cells"]) != set(attrs["payload_keys"]):
            raise serializers.ValidationError("cells must carry exactly the payload keys")
        return attrs


class _WebhookColumnConfigFields(serializers.Serializer):
    """What a webhook column waits on, where it sends, what rides, and
    how often (one of the presets): the fields the add and the PATCH
    share. Each adds only what it can honour."""

    destination_id = serializers.CharField(max_length=26)
    wait_keys = serializers.ListField(
        child=serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH),
        min_length=1,
        max_length=MAX_SHEET_COLUMNS,
    )
    payload_keys = serializers.ListField(
        child=serializers.RegexField(COLUMN_KEY_GRAMMAR, max_length=COLUMN_KEY_MAX_LENGTH),
        min_length=1,
        max_length=MAX_SHEET_COLUMNS,
    )
    # Any positive number of seconds: the presets are the drawer's offer,
    # not the wire's law.
    interval_seconds = serializers.IntegerField(min_value=1, default=DEFAULT_WEBHOOK_CADENCE_SECONDS)

    def validate_wait_keys(self, value: list[str]) -> list[str]:
        return _unique_keys(value)

    def validate_payload_keys(self, value: list[str]) -> list[str]:
        return _unique_keys(value)


class WebhookColumnPatchRequest(_WebhookColumnConfigFields):
    """PATCH /v1/sheets/{id}/columns/{key}/webhook: the whole config,
    rewritten, plus whether it runs."""

    enabled = serializers.BooleanField(default=True)


class WebhookColumnAddRequest(_WebhookColumnConfigFields):
    """POST /v1/sheets/{id}/columns/webhook: the config plus the label the
    column's key derives from. A new column always runs, so `enabled` is
    not a field here: a request cannot send what the add would ignore."""

    label = serializers.CharField(max_length=COLUMN_LABEL_MAX_LENGTH)


def _unique_keys(value: list[str]) -> list[str]:
    if len(set(value)) != len(value):
        raise serializers.ValidationError("column keys must be unique")
    return value
