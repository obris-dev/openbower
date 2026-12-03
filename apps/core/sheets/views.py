"""`/v1/sheets`: the sheets CRUD + rows + CSV import.

Session-authed; every query scopes through the caller's
account via the service (foreign ids read as not-found). No export
endpoint on purpose: exports build client-side from the rows pages."""

from __future__ import annotations

import logging
from functools import cached_property

from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from agents.models import Agent
from agents.serializers import AgentConfigRequest
from agents.services import AgentNotFound, AgentOutputsInUse, AgentService
from auth_client.authentication import AppSessionAuthentication
from common.views import ScopedView
from openbower_kernel.fields import min_ulid_at
from openbower_kernel.pagination import next_cursor_from, parse_limit
from openbower_schema.agents import AgentConfig
from openbower_schema.fills import ColumnAgentWire, FillRunPage
from openbower_schema.sheets import (
    AiColumn,
    FoldersList,
    ImportResult,
    PlainColumn,
    RowsAdded,
    RowsCellsSet,
    RowsDeleted,
    SheetRowsPage,
    SheetsPage,
    SkippedCellWire,
    WebhookColumn,
)
from openbower_schema.webhooks import WebhookColumnPreviewResponse, WebhookColumnTestResponse
from resource_server import MachineTokenAuthentication
from telemetry.actions import track_action
from telemetry.constants import ColumnAgent, TelemetryEvent
from telemetry.events import ColumnAdded, FillStarted, SheetCreated
from webhooks.serializers import delivery_model

from .column_refusals import column_refusal_status
from .constants import (
    DEFAULT_INDEX_PAGE,
    DEFAULT_ROWS_PAGE,
    IMPORT_BODY_OVERHEAD,
    LABEL_MAX_LENGTH,
    MAX_CSV_BYTES,
    MAX_INDEX_PAGE,
    MAX_ROWS_PAGE,
    FillErrorCode,
    RowSource,
    SheetKind,
    SheetOrigin,
)
from .ingest.accept import accept_push
from .ingest.refusals import PUSH_REFUSALS, push_refusal
from .models import Folder, Sheet
from .operations.append_rows import AppendRowsOperation, SheetNotAppendable
from .operations.import_csv import CsvTooLarge, CsvUnusable, ImportCsvOperation
from .operations.set_cells import SetCellsOperation, SetRowsCellsOperation
from .rows import rows_without_external_ids
from .serializers import (
    AiColumnRequest,
    ColumnAddRequest,
    ColumnFillRequest,
    ColumnOrderRequest,
    ColumnRenameRequest,
    FolderRequest,
    IngestRequest,
    RowCellsPatchRequest,
    RowsAddRequest,
    RowsCellsPatchRequest,
    RowsDeleteRequest,
    SheetCreateRequest,
    SheetPatchRequest,
    WebhookColumnAddRequest,
    WebhookColumnPatchRequest,
    WebhookColumnTestRequest,
    fill_run_wire,
    fill_runs_wire,
    folder_wire,
    ingest_schema_wire,
    row_wire,
    sheet_detail_wire,
    sheet_wire,
)
from .services.ai_columns import AiColumnService
from .services.cell_detail import CellDetailService
from .services.columns import ColumnNotFound, ColumnRefused, ColumnService
from .services.fill_admission import FillAdmissionService, FillColumnNotFound, FillRefused
from .services.fills import FillNotFound, FillService
from .services.sheets import (
    AllRowsExcept,
    CellRefused,
    ColumnNotWritable,
    FolderNotFound,
    FolderService,
    FoldersFull,
    InvalidRowCursor,
    RowCursor,
    RowNotFound,
    RowSelection,
    SheetFull,
    SheetIsLog,
    SheetNotFound,
    SheetService,
    SomeRows,
)
from .services.webhook_columns import WebhookColumnRefused, WebhookColumnService
from .services.workflows import NodeNotFound

logger = logging.getLogger(__name__)

# Column kinds as the contract names them, for the column_added event.
_PLAIN_KIND = PlainColumn.model_fields["kind"].default
_AI_KIND = AiColumn.model_fields["kind"].default
_WEBHOOK_KIND = WebhookColumn.model_fields["kind"].default

# Refusal codes that answer 409 (a conflict with the resource's state:
# the same request succeeds once the world changes, or belongs to
# another surface, as a saved agent's edit belongs to the builder);
# every other FillRefused code is a 400 (the request itself
# must change, by narrowing the ask or by configuring the deployment).
# Both ride the sibling envelope ({error: <code>, detail}): the client
# classifies by CODE and renders the detail verbatim (tier 1).
_FILL_CONFLICT_CODES = frozenset({FillErrorCode.FILL_ACTIVE, FillErrorCode.FILLS_FULL, FillErrorCode.AGENT_SAVED})


def _log_route(e: SheetIsLog) -> Response:
    """A log's life is its sources' too: renaming or deleting one here
    would leave them (and a hosted source's listener) behind, so its own
    route does both."""
    return Response({"error": e.code, "detail": str(e)}, status=409)


def _window_bound(request: Request, name: str) -> str:
    """A time-window bound off `?<name>=`, as the id cutoff it means
    (ids are time, `min_ulid_at`), or "" when absent. An instant with an
    offset: the client computes its tabs in the user's own time zone.
    Every unusable value is a 400: a well-formed but impossible date makes
    the parser raise, and an instant before 1970 has no ULID."""
    raw = request.query_params.get(name, "")
    if not raw:
        return ""
    refusal = ValidationError(f"?{name}= must be an ISO 8601 instant with an offset, from 1970 on")
    try:
        at = parse_datetime(raw)
    except ValueError:
        raise refusal from None
    if at is None or timezone.is_naive(at) or at.timestamp() < 0:
        raise refusal
    return min_ulid_at(at)


def _kind_filter(request: Request) -> SheetKind | None:
    """`?kind=` narrows the sheets index to one kind, or None when absent.
    A kind this server does not have is a 400, never an empty page: an
    empty page would read as "no such sheets"."""
    raw = request.query_params.get("kind", "")
    if not raw:
        return None
    try:
        return SheetKind(raw)
    except ValueError:
        choices = ", ".join(kind.value for kind in SheetKind)
        raise ValidationError(f"?kind= must be one of: {choices}") from None


def _fill_refusal_status(e: FillRefused) -> int:
    """One classifier for every fill refusal, so a code added to the
    conflict set reaches every endpoint that answers one."""
    return 409 if e.code in _FILL_CONFLICT_CODES else 400


class _ScopedView(ScopedView):
    @cached_property
    def sheets(self) -> SheetService:
        return SheetService(account_id=self.request.user.account_id)

    @cached_property
    def folders(self) -> FolderService:
        return FolderService(account_id=self.request.user.account_id, user_id=self.request.user.id)

    @cached_property
    def columns(self) -> ColumnService:
        return ColumnService(account_id=self.request.user.account_id, user_id=self.request.user.id)

    @cached_property
    def fill_admission(self) -> FillAdmissionService:
        return FillAdmissionService(account_id=self.request.user.account_id, user_id=self.request.user.id)

    @cached_property
    def agents(self) -> AgentService:
        return AgentService(account_id=self.request.user.account_id)

    @cached_property
    def fills(self) -> FillService:
        return FillService(account_id=self.request.user.account_id)

    @cached_property
    def cell_details(self) -> CellDetailService:
        return CellDetailService(account_id=self.request.user.account_id)

    @cached_property
    def ai_columns(self) -> AiColumnService:
        return AiColumnService(account_id=self.request.user.account_id, user_id=self.request.user.id)

    @cached_property
    def webhook_columns(self) -> WebhookColumnService:
        return WebhookColumnService(account_id=self.request.user.account_id, user_id=self.request.user.id)

    def _sheet_or_404(self, sheet_id: str) -> Sheet:
        try:
            return self.sheets.get(sheet_id)
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e

    def _folder_or_404(self, folder_id: str) -> Folder:
        try:
            return self.folders.get(folder_id)
        except FolderNotFound as e:
            raise NotFound("no folder with that id") from e


class SheetsView(_ScopedView):
    # The sheets collection is where a machine producer both enumerates
    # and creates a sheet to push into, so BOTH methods ride the machine
    # lane. The index is every kind, and only a standard sheet takes a push
    # (a log's rows come from its signal), so `?kind=standard` is the
    # producer's "which sheets can I push to?"; account/user scoping (no session
    # state) makes a machine token safe on either. Every other sheets
    # endpoint keeps the cookie-only default, which also proves the per-view
    # scoping. Cookie auth is listed FIRST so a browser's 401 (an expired
    # session) carries the `Cookie` challenge, not `Bearer`; the machine
    # class returns None without a Bearer header, so it still authenticates
    # a real machine token.
    authentication_classes = [AppSessionAuthentication, MachineTokenAuthentication]

    def get(self, request: Request) -> Response:
        limit = parse_limit(request, default=DEFAULT_INDEX_PAGE, maximum=MAX_INDEX_PAGE)
        after = request.query_params.get("after", "")
        kind = _kind_filter(request)
        rows = self.sheets.page(after_id=after, limit=limit, kind=kind)
        page = SheetsPage(items=[sheet_wire(x) for x in rows], next_cursor=next_cursor_from(rows, limit=limit))
        return Response(page.model_dump())

    def post(self, request: Request) -> Response:
        serializer = SheetCreateRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        columns = [PlainColumn(**column) for column in data["columns"]]
        target_sheet = self.sheets.create(
            owner_id=self.request.user.id,
            label=data["label"],
            columns=columns,
            origin=SheetOrigin.MANUAL,
        )
        track_action(request, TelemetryEvent.SHEET_CREATED, SheetCreated(origin=target_sheet.origin))
        return Response(sheet_wire(target_sheet), status=201)


class SheetDetailView(_ScopedView):
    def get(self, request: Request, id: str) -> Response:
        return Response(sheet_detail_wire(self._sheet_or_404(id)))

    def patch(self, request: Request, id: str) -> Response:
        serializer = SheetPatchRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        target_sheet = self._sheet_or_404(id)
        # One PATCH, one outcome: a bad folder id must not leave a
        # half-applied rename behind, nor a refused rename a move.
        try:
            with transaction.atomic():
                if "label" in data:
                    target_sheet = self.sheets.rename(target_sheet, label=data["label"])
                if "folder_id" in data:
                    try:
                        target_sheet = self.sheets.move(target_sheet, folder_id=data["folder_id"])
                    except FolderNotFound:
                        raise ValidationError("no folder with that id") from None
                if "autofill" in data:
                    target_sheet = self.sheets.set_autofill(target_sheet, on=data["autofill"])
        except SheetIsLog as e:
            return _log_route(e)
        return Response(sheet_detail_wire(target_sheet))

    def delete(self, request: Request, id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        try:
            self.sheets.delete(target_sheet)
        except SheetIsLog as e:
            return _log_route(e)
        return Response(status=204)


class SheetRowsView(_ScopedView):
    def get(self, request: Request, id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        limit = parse_limit(request, default=DEFAULT_ROWS_PAGE, maximum=MAX_ROWS_PAGE)
        after = request.query_params.get("after", "")
        try:
            cursor = RowCursor.parse(after) if after else None
        except InvalidRowCursor as e:
            raise ValidationError("?after= must be a cursor this sheet handed out") from e
        # ?since= is inclusive, ?until= exclusive (Yesterday is since
        # yesterday's midnight until today's).
        since_id = _window_bound(request, "since")
        before_id = _window_bound(request, "until")
        if (since_id or before_id) and target_sheet.kind != SheetKind.LOG:
            raise ValidationError("a time window applies to a log")
        rows = self.sheets.rows_page(target_sheet, after=cursor, limit=limit, since_id=since_id, before_id=before_id)
        states = self.fills.cell_states_for_rows(target_sheet, rows)
        next_cursor = next_cursor_from(rows, limit=limit, cursor=lambda row: RowCursor(str(row.id), row.rank).wire())
        items = [row_wire(r, states.get(str(r.id), {})) for r in rows]
        page = SheetRowsPage(items=items, next_cursor=next_cursor)
        return Response(page.model_dump())

    def post(self, request: Request, id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        serializer = RowsAddRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = AppendRowsOperation(
                account_id=self.request.user.account_id,
                target_sheet=target_sheet,
                rows=rows_without_external_ids(serializer.validated_data["rows"]),
                source=RowSource.MANUAL,
            ).run()
        except SheetNotAppendable as e:
            return Response({"error": e.code, "detail": str(e)}, status=409)
        except (SheetFull, ColumnNotWritable) as e:
            raise ValidationError(str(e)) from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        target_sheet.refresh_from_db()
        states = self.fills.cell_states_for_rows(target_sheet, report.created)
        rows = [row_wire(row, states.get(str(row.id), {})) for row in report.created]
        receipt = RowsAdded(added=report.added, row_count=target_sheet.row_count, rows=rows)
        return Response(receipt.model_dump(), status=201)

    def patch(self, request: Request, id: str) -> Response:
        """A person setting cells on many rows in one write (a pasted
        block, a cleared range): 200 with the rows as they now read, the
        cells skipped because the type refused their value, and the rows that were gone.
        A column no person can set refuses the whole write: the
        {error, detail} envelope at 400."""
        target_sheet = self._sheet_or_404(id)
        serializer = RowsCellsPatchRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        rows = [(item["row_id"], item["data"]) for item in serializer.validated_data["rows"]]
        try:
            report = SetRowsCellsOperation(
                account_id=self.request.user.account_id, target_sheet=target_sheet, rows=rows
            ).run()
        except CellRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        states = self.fills.cell_states_for_rows(target_sheet, report.rows)
        receipt = RowsCellsSet(
            rows=[row_wire(row, states.get(str(row.id), {})) for row in report.rows],
            skipped=[
                SkippedCellWire(row_id=skip.row_id, column_key=skip.column_key, detail=skip.detail)
                for skip in report.skipped
            ],
            missing=report.missing,
        )
        return Response(receipt.model_dump())

    def delete(self, request: Request, id: str) -> Response:
        """The rows named, or every row but the ones named: the sheet's
        selection, deleted under the sheet lock; 200 with the receipt."""
        target_sheet = self._sheet_or_404(id)
        serializer = RowsDeleteRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if data["all"]:
            selection: RowSelection = AllRowsExcept(tuple(data.get("keep", [])))
        else:
            selection = SomeRows(tuple(data["row_ids"]))
        try:
            removed = self.sheets.delete_rows(target_sheet, selection)
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(RowsDeleted(deleted=removed.deleted, row_count=removed.row_count).model_dump())


class CellDetailView(_ScopedView):
    """GET /v1/sheets/{id}/rows/{row_id}/cells/{key}: what the cell's
    record says about it (CellDetailWire), read when a person opens the
    cell. Any column; a cell no writer has reached answers with every
    field empty. 404 for a missing sheet, row or column."""

    def get(self, request: Request, id: str, row_id: str, key: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        try:
            detail = self.cell_details.detail(target_sheet, row_id=row_id, key=key)
        except ColumnNotFound as e:
            raise NotFound("no column with that key") from e
        except RowNotFound as e:
            raise NotFound("no row with that id") from e
        return Response(detail.model_dump())


class SheetRowView(_ScopedView):
    """PATCH /v1/sheets/{id}/rows/{row_id} {data}: a person setting cells
    on one row (the values replace what is there; the 200 body is the
    row with its states, so the sheet swaps it in without a re-read).
    A refusal is the {error, detail} envelope at 400, the detail the
    server's own sentence. DELETE: the row goes with its cell states
    and its webhook runs; 204."""

    def patch(self, request: Request, id: str, row_id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        serializer = RowCellsPatchRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            report = SetCellsOperation(
                account_id=self.request.user.account_id,
                target_sheet=target_sheet,
                row_id=row_id,
                cells=serializer.validated_data["data"],
            ).run()
        except CellRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except RowNotFound as e:
            raise NotFound("no row with that id") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        states = self.fills.cell_states_for_rows(target_sheet, [report.row])
        return Response(row_wire(report.row, states.get(str(report.row.id), {})))

    def delete(self, request: Request, id: str, row_id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        try:
            self.sheets.delete_row(target_sheet, row_id)
        except RowNotFound as e:
            raise NotFound("no row with that id") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(status=204)


class SheetIngestView(_ScopedView):
    """POST /v1/sheets/{id}/ingest: the ASYNC row push (the webhook).

    A minted machine key (or a session) pushes rows; we validate them and
    the target sheet (account-scoped, so a key only reaches its owner's
    sheets), publish the batch to the ingest bus, and return 202 once the
    broker acked it. The rows are NOT in the sheet on return: the ingest
    worker appends them off the bus, deduped on the request's `request_id`, skipping a row
    whose `external_id` the sheet already holds, and the append starts the
    sheet's workflow for them. A deployment with no bus
    configured logs and drops the batch (sheets.ingest.publisher). Same
    auth pair and order as the sheets collection.
    """

    authentication_classes = [AppSessionAuthentication, MachineTokenAuthentication]

    def get(self, request: Request, id: str) -> Response:
        """GET /v1/sheets/{id}/ingest: the pushable row schema, the
        columns a producer OWNS with their keys and types, so a push can
        be built without guessing. A column the system fills is absent:
        its value is written with the record of what filled it, which a
        push cannot carry, so sending its key is refused. Same
        account-scoped auth as the push."""
        return Response(ingest_schema_wire(self._sheet_or_404(id)))

    def post(self, request: Request, id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        body = IngestRequest(data=request.data)
        body.is_valid(raise_exception=True)
        user = self.request.user
        try:
            accepted = accept_push(
                target_sheet,
                body.validated_data["rows"],
                request_id=body.validated_data.get("request_id"),
                account_id=user.account_id,
                user_id=user.id,
                source=RowSource.PUSH,
            )
        except PUSH_REFUSALS as e:
            return push_refusal(e)
        return Response(accepted.model_dump(), status=202)


class ColumnsView(_ScopedView):
    """POST /v1/sheets/{id}/columns: append one BLANK column (the
    CSV-template flow, for values typed or pasted in; an AI column
    create REFUSES a key a column already holds). Refusals ride
    the sibling envelope: the client classifies by CODE and renders
    the detail verbatim (tier 1). The 200 body is the updated sheet
    detail, so the sheet re-renders its columns from the response."""

    def post(self, request: Request, id: str) -> Response:
        serializer = ColumnAddRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            target_sheet = self.columns.add_column(id, label=data["label"], column_type=data["type"])
        except ColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=column_refusal_status(e))
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        track_action(request, TelemetryEvent.COLUMN_ADDED, ColumnAdded(kind=_PLAIN_KIND, type=data["type"]))
        return Response(sheet_detail_wire(target_sheet))


class ColumnOrderView(_ScopedView):
    """PATCH /v1/sheets/{id}/column-order {keys}: reorder the sheet's
    columns. The 200 body is the updated sheet detail, the same shape
    the sibling column writes return, so the sheet re-renders its
    columns from the response rather than trusting its own optimistic
    move."""

    def patch(self, request: Request, id: str) -> Response:
        serializer = ColumnOrderRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            target_sheet = self.columns.reorder(id, keys=serializer.validated_data["keys"])
        except ColumnRefused as e:
            # Caught at the BASE and classified by code, the same way
            # the sibling column write above does it: a refusal added
            # to reorder() later gets a status here instead of escaping
            # as a 500.
            return Response({"error": e.code, "detail": str(e)}, status=column_refusal_status(e))
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(sheet_detail_wire(target_sheet))


class AiColumnView(_ScopedView):
    """POST /v1/sheets/{id}/columns/ai: add the AI column set (its agent
    and node with it) in the service's one transaction, and answer with
    the sheet detail, the shape every columns write returns. No fill:
    the client fills the new column next (POST .../columns/{key}/fill)."""

    def post(self, request: Request, id: str) -> Response:
        serializer = AiColumnRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        config = AgentConfig(**data["config"]) if data.get("config") is not None else None
        try:
            target_sheet = self.ai_columns.add(id, config=config, agent_id=data["agent_id"])
        except FillRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=_fill_refusal_status(e))
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        except AgentNotFound as e:
            raise NotFound("no agent with that id") from e
        if config is not None:
            agent, provider = ColumnAgent.OWN, config.provider
        else:
            agent = ColumnAgent.SAVED
            # The column is already created: a saved agent deleted since
            # leaves the event without its provider, never the add a 500.
            try:
                provider = self.agents.get(data["agent_id"]).provider
            except AgentNotFound:
                provider = None
        added = ColumnAdded(kind=_AI_KIND, agent=agent)
        if provider:
            added["provider"] = provider
        track_action(request, TelemetryEvent.COLUMN_ADDED, added)
        return Response(sheet_detail_wire(target_sheet), status=201)


class ColumnWebhookTestView(_ScopedView):
    """POST /v1/sheets/{id}/columns/webhook/test: one sample digest to a
    destination, sent now. Answers 200 with the delivery and the envelope
    it carried whatever the receiver did, since a failed delivery is an
    API object. Every refusal names something in the body the caller
    changes, so it is a 400 with a code."""

    def post(self, request: Request, id: str) -> Response:
        serializer = WebhookColumnTestRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            sent = self.webhook_columns.test(
                id,
                key=data["key"],
                destination_id=data["destination_id"],
                wait_keys=data["wait_keys"],
                payload_keys=data["payload_keys"],
                row_id=data["row_id"],
                cells=data["cells"],
            )
        except WebhookColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except NodeNotFound as e:
            logger.warning("webhook column read: node gone (%s)", e)
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        delivery = delivery_model(sent.delivery)
        body = WebhookColumnTestResponse(delivery=delivery, envelope=sent.envelope)
        return Response(body.model_dump())


class ColumnWebhookPreviewView(_ScopedView):
    """POST /v1/sheets/{id}/columns/webhook/preview: the envelope a test
    send of this body would carry, rendered and sent nowhere, so the
    sheet shows the truth before a send. The test route's body."""

    def post(self, request: Request, id: str) -> Response:
        serializer = WebhookColumnTestRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            envelope = self.webhook_columns.preview(
                id,
                key=data["key"],
                destination_id=data["destination_id"],
                wait_keys=data["wait_keys"],
                payload_keys=data["payload_keys"],
                row_id=data["row_id"],
                cells=data["cells"],
            )
        except WebhookColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except NodeNotFound as e:
            logger.warning("webhook column read: node gone (%s)", e)
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        body = WebhookColumnPreviewResponse(envelope=envelope)
        return Response(body.model_dump())


class ColumnWebhookView(_ScopedView):
    """POST /v1/sheets/{id}/columns/webhook: add a Send webhook column
    (its path and two nodes with it). 201 with the sheet detail, the
    shape every columns write returns. Body references refuse 400 with
    a code; the column's own name refuses as a column add does."""

    def post(self, request: Request, id: str) -> Response:
        serializer = WebhookColumnAddRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            target_sheet = self.webhook_columns.add(
                id,
                label=data["label"],
                destination_id=data["destination_id"],
                wait_keys=data["wait_keys"],
                payload_keys=data["payload_keys"],
                interval_seconds=data["interval_seconds"],
            )
        except WebhookColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except NodeNotFound as e:
            logger.warning("webhook column read: node gone (%s)", e)
            raise NotFound("no column with that key") from e
        except ColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=column_refusal_status(e))
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        track_action(request, TelemetryEvent.COLUMN_ADDED, ColumnAdded(kind=_WEBHOOK_KIND))
        return Response(sheet_detail_wire(target_sheet), status=201)


class ColumnWebhookDetailView(_ScopedView):
    """GET /v1/sheets/{id}/columns/{key}/webhook: the column as
    configured. PATCH: the whole config, rewritten. The key sits in its
    own segment, as the fill and prompt routes place it, so no column
    key can shadow a literal route (the `columns/ai` and
    `columns/webhook` collections are the reserved keys)."""

    def get(self, request: Request, id: str, key: str) -> Response:
        try:
            config = self.webhook_columns.config(id, key)
        except WebhookColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except NodeNotFound as e:
            logger.warning("webhook column read: node gone (%s)", e)
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(config.model_dump())

    def patch(self, request: Request, id: str, key: str) -> Response:
        serializer = WebhookColumnPatchRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        try:
            config = self.webhook_columns.update(
                id,
                key,
                destination_id=data["destination_id"],
                wait_keys=data["wait_keys"],
                payload_keys=data["payload_keys"],
                interval_seconds=data["interval_seconds"],
                enabled=data["enabled"],
            )
        except WebhookColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=400)
        except NodeNotFound as e:
            logger.warning("webhook column read: node gone (%s)", e)
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(config.model_dump())


class ColumnDetailView(_ScopedView):
    """PATCH /v1/sheets/{id}/columns/{key} {label}: relabel one column.
    DELETE: remove it and everything it holds.

    Delete takes ANY column, not only an AI one: a plain column is the
    same operation with less to clean up, and a sheet the user cannot
    tidy is the worse failure. The 200 body is the updated sheet
    detail, the shape every columns write returns."""

    def patch(self, request: Request, id: str, key: str) -> Response:
        serializer = ColumnRenameRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            target_sheet = self.columns.rename(id, key=key, label=serializer.validated_data["label"])
        except ColumnNotFound as e:
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(sheet_detail_wire(target_sheet))

    def delete(self, request: Request, id: str, key: str) -> Response:
        try:
            target_sheet = self.columns.delete(id, key=key)
        except ColumnRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=column_refusal_status(e))
        except ColumnNotFound as e:
            raise NotFound("no column with that key") from e
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        return Response(sheet_detail_wire(target_sheet))


class ColumnFillView(_ScopedView):
    """POST /v1/sheets/{id}/columns/{key}/fill: a NEW fill over the
    column's rows never tried (the column names everything except the
    optional `max_row_count` scope, and the fill reads the agent's
    config live). The 201 body is the fill envelope."""

    def post(self, request: Request, id: str, key: str) -> Response:
        serializer = ColumnFillRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            fill = self.fill_admission.fill_column(
                sheet_id=id,
                column_key=key,
                max_row_count=serializer.validated_data["max_row_count"],
            )
        except FillRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=_fill_refusal_status(e))
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        except FillColumnNotFound as e:
            raise NotFound("no fill column with that key") from e
        except AgentNotFound as e:
            raise NotFound("no agent with that id") from e
        # 0 is the serializer's "all rows"; a count names the first N.
        scoped = bool(serializer.validated_data["max_row_count"])
        track_action(request, TelemetryEvent.FILL_STARTED, FillStarted(scoped=scoped))
        return Response(fill_run_wire(fill), status=201)


class ColumnAgentView(_ScopedView):
    """GET and PATCH /v1/sheets/{id}/columns/{key}/agent: the agent
    filling the column (what its next fill would run), and the edit of
    a column's OWN agent from the column. A saved agent reads here but
    is edited only in the agent builder (409 agent_saved). A fill reads
    its agent live, so an edit reaches a running fill's next row and
    every row a later fill reaches."""

    def get(self, request: Request, id: str, key: str) -> Response:
        try:
            agent = self.columns.column_agent(id, column_key=key)
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        except FillColumnNotFound as e:
            raise NotFound("no fill column with that key") from e
        except AgentNotFound as e:
            raise NotFound("no agent with that id") from e
        return Response(_column_agent_wire(agent))

    def patch(self, request: Request, id: str, key: str) -> Response:
        serializer = AgentConfigRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        config = AgentConfig(**serializer.validated_data)
        try:
            agent = self.columns.update_column_agent(id, column_key=key, config=config)
        except FillRefused as e:
            return Response({"error": e.code, "detail": str(e)}, status=_fill_refusal_status(e))
        except AgentOutputsInUse as e:
            return Response({"error": e.code, "detail": str(e)}, status=409)
        except SheetNotFound as e:
            raise NotFound("no sheet with that id") from e
        except FillColumnNotFound as e:
            raise NotFound("no fill column with that key") from e
        except AgentNotFound as e:
            raise NotFound("no agent with that id") from e
        return Response(_column_agent_wire(agent))


class SheetFillsView(_ScopedView):
    """GET /v1/sheets/{id}/fills?after=: the sheet's LIVE fill runs,
    keyset by -id, plus the per-column summaries the tracker renders
    (server truth: the totals, the newest run's status, and its error
    when it failed, never a 4xx; a client sum over one page of runs
    silently undercounts once history outgrows the page)."""

    def get(self, request: Request, id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        limit = parse_limit(request, default=DEFAULT_INDEX_PAGE, maximum=MAX_INDEX_PAGE)
        after = request.query_params.get("after", "")
        runs = list(self.fills.page_for_sheet(str(target_sheet.id), after_id=after, limit=limit))
        page = FillRunPage(
            runs=fill_runs_wire(runs),
            columns=self.fills.column_summaries(target_sheet),
            next_cursor=next_cursor_from(runs, limit=limit),
        )
        return Response(page.model_dump())


class FillCancelView(_ScopedView):
    def post(self, request: Request, id: str, fill_run_id: str) -> Response:
        target_sheet = self._sheet_or_404(id)
        try:
            fill = self.fills.get(fill_run_id)
        except FillNotFound as e:
            raise NotFound("no fill with that id") from e
        # The route nests under a sheet; a fill of another sheet must not
        # be addressable through this one's URL.
        if fill.target_id != str(target_sheet.id):
            raise NotFound("no fill with that id")
        return Response(fill_run_wire(self.fills.cancel(fill_run_id)))


def _column_agent_wire(agent: Agent) -> dict:
    wire = ColumnAgentWire(
        agent_id=str(agent.id), agent_label=agent.label, saved=not agent.ephemeral, config=agent.config()
    )
    return wire.model_dump()


class SheetImportView(_ScopedView):
    """POST multipart {file, label?}: a CSV becomes a plain sheet. The
    filename (sans extension) is the default label so a quick drop needs
    no form at all."""

    def post(self, request: Request) -> Response:
        # Reject on the DECLARED size before touching request.FILES:
        # reading FILES parses the whole multipart body, so the cap must
        # fire first or an oversized upload gets buffered just to be
        # refused. (A deployment still wants the reverse proxy capping
        # bodies; this is the app-side floor.)
        raw_length = str(request.META.get("CONTENT_LENGTH") or "0")
        # Some servers pass the header through unvalidated; junk reads
        # as absent rather than a 500.
        declared = int(raw_length) if raw_length.isdecimal() else 0
        if declared > MAX_CSV_BYTES + IMPORT_BODY_OVERHEAD:
            raise ValidationError(f"the file exceeds {MAX_CSV_BYTES // (1024 * 1024)}MB")
        upload = request.FILES.get("file")
        if upload is None:
            raise ValidationError("a CSV file upload is required")
        if upload.size > MAX_CSV_BYTES:
            raise ValidationError(f"the file exceeds {MAX_CSV_BYTES // (1024 * 1024)}MB")
        # Filename fallback, then a last resort: a file literally named
        # ".csv" must not create a nameless sheet.
        label = str(request.data.get("label", "")).strip() or upload.name.rsplit(".", 1)[0]
        label = label[:LABEL_MAX_LENGTH] or "Imported sheet"
        operation = ImportCsvOperation(
            account_id=request.user.account_id, user_id=request.user.id, label=label, raw=upload.read()
        )
        try:
            stats = operation.run()
        except (CsvUnusable, CsvTooLarge) as e:
            raise ValidationError(str(e)) from e
        wire = ImportResult(sheet=sheet_wire(stats.target), rows=stats.rows, skipped=stats.skipped)
        track_action(request, TelemetryEvent.SHEET_CREATED, SheetCreated(origin=stats.target.origin))
        return Response(wire.model_dump(), status=201)


class FoldersView(_ScopedView):
    def get(self, request: Request) -> Response:
        # Folders are a small, unbounded-by-nothing user taxonomy; the
        # whole set ships (no paging, deliberately unlike the sheets).
        folders = self.folders.all()
        counts = self.folders.sheet_counts([str(f.id) for f in folders])
        items = [folder_wire(f, sheet_count=counts.get(str(f.id), 0)) for f in folders]
        return Response(FoldersList(items=items).model_dump())

    def post(self, request: Request) -> Response:
        serializer = FolderRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            created = self.folders.create(label=serializer.validated_data["label"])
        except FoldersFull as e:
            raise ValidationError(str(e)) from e
        return Response(folder_wire(created, sheet_count=0), status=201)


class FolderDetailView(_ScopedView):
    def patch(self, request: Request, id: str) -> Response:
        serializer = FolderRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        folder = self.folders.rename(self._folder_or_404(id), label=serializer.validated_data["label"])
        count = self.folders.sheet_counts([str(folder.id)]).get(str(folder.id), 0)
        return Response(folder_wire(folder, sheet_count=count))

    def delete(self, request: Request, id: str) -> Response:
        self.folders.delete(self._folder_or_404(id))
        return Response(status=204)
