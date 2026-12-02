"""Sheet services: all ORM access for the sheets domain. Account-scoped
instance services (cross-tenant access fails as not-found, exactly like
a missing row, so foreign ids are not an oracle)."""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import NamedTuple

from django.db import transaction
from django.db.models import Count, QuerySet
from django.utils import timezone

from agents.services import AgentService
from jobs.services import JobService
from openbower_kernel.batches import iter_id_pages
from openbower_kernel.fields import is_valid_ulid
from openbower_kernel.ranks import RankError, key_between, keys_between, respace_keys
from openbower_kernel.ranks import validate as validate_rank
from openbower_schema.cell_types import CellTypeMismatch, normalize_row
from openbower_schema.sheets import SheetColumn, WorkflowColumn

from ..cells import CellMismatch, CellWrite, Landed, LandingContext, RowLanding, RowVerdict
from ..constants import (
    CELL_MAX_LENGTH,
    FILL_WRITE_BATCH,
    MAX_FOLDERS,
    MAX_SHEET_ROWS,
    RANK_MAX_LENGTH,
    RANK_REBALANCE_LENGTH,
    CellErrorCode,
    SheetErrorCode,
    SheetKind,
)
from ..models import Folder, NodeRun, Sheet, SheetRow
from ..rows import IncomingRow
from . import cell_truth, fill_progress, webhook_runs
from .cell_truth import CellRecord
from .workflows import WorkflowService

logger = logging.getLogger(__name__)


class SheetFull(Exception):
    """Adding rows would exceed MAX_SHEET_ROWS."""


class FoldersFull(Exception):
    """Creating a folder would exceed MAX_FOLDERS."""


class SheetNotFound(Exception):
    """Missing OR foreign sheet (cross-tenant reads as not-found)."""


class FolderNotFound(Exception):
    """Missing OR foreign folder (cross-tenant reads as not-found)."""


class ColumnNotWritable(Exception):
    """A row carried a key for a column whose cells are RECORDED: its
    value and its truth are written together by the landing, and this
    writer writes rows and nothing else, so the value would land with
    no record and read as never attempted forever (no barrier ever
    completes for it, and the row it belongs to never sends). A CALLER
    bug, not a per-row hazard: authored VALUES clamp here rather than
    reject, but a key no door may send is a door to fix."""


class RowNotFound(Exception):
    """Missing row OR one outside the given sheet (reads as not-found)."""


class CellRefused(Exception):
    """A person's write on a cell the sheet will not take as written:
    `code` is the machine leg the view maps to a status, str(self) is
    server-authored copy the client renders verbatim (tier 1). A
    refusal, never a flag: a machine's mismatched answer is recorded
    as TYPE_MISMATCH and the row moves on, but a person's is handed
    back so they can fix the value they meant."""

    code = CellErrorCode.CELL_REFUSED


class CellTypeRefused(CellRefused):
    """The value does not fit the column's type."""

    code = CellErrorCode.CELL_TYPE_MISMATCH

    def __init__(self, *, column_label: str, why: str) -> None:
        super().__init__(f"{column_label} will not take that value: {why}")


class CellNotWritable(CellRefused):
    """The column holds no value a person can set: a Send webhook column
    is its send state."""

    code = CellErrorCode.COLUMN_NOT_WRITABLE

    def __init__(self, *, column_label: str) -> None:
        super().__init__(f"{column_label} holds its send state, not a value you can set.")


class CellImmutable(CellRefused):
    """The column is immutable: its values arrive with the row (a log's
    base column), and no person edits them."""

    code = CellErrorCode.COLUMN_NOT_WRITABLE

    def __init__(self, *, column_label: str) -> None:
        super().__init__(f"{column_label} comes with the row and cannot be edited.")


class CellColumnUnknown(CellRefused):
    """The body names a column the sheet does not have. A refusal, not
    a 404: the row and the sheet exist, the key in the body is wrong."""

    code = CellErrorCode.CELL_COLUMN_UNKNOWN

    def __init__(self, key: str) -> None:
        super().__init__(f"This sheet has no column with key {key}.")


class RowSelectionUnsupported(Exception):
    """A rows delete was handed a selection shape it has no rule for.
    Raised rather than judged: the one default a delete must never
    fall through to is the whole sheet."""

    def __init__(self, selection: object) -> None:
        super().__init__(f"no rule for a rows delete over {type(selection).__name__}")


class CellWrittenTwice(Exception):
    """A landing carried two writes for one cell. The ledger takes one
    record per cell per statement, so this is refused before anything
    is written: a CALLER bug (a processor emits one write per column it
    fills), never a per-row hazard."""

    def __init__(self, row_id: str, keys: Sequence[str]) -> None:
        names = ", ".join(repr(key) for key in keys)
        super().__init__(f"row {row_id}: {names} written twice in one landing")
        self.row_id = row_id
        self.keys = list(keys)


class SheetIsLog(Exception):
    """A rename or delete of a log as a plain sheet: a log's life is its
    sources' too (and a hosted source's listener's label), so its own
    service renames and deletes it (`rename_log`, `delete_log`) with them
    beside."""

    code = SheetErrorCode.LOG_ROUTE

    def __init__(self, sheet_id: str) -> None:
        super().__init__("a log is renamed and deleted from its own page")
        self.sheet_id = sheet_id


class LogRowsFixed(Exception):
    """A move on a log: its sheet order is arrival order, fixed at append
    (newest first), and every reader of it relies on that."""


class RowRankTooDeep(Exception):
    """A move would write a rank past the column bound: the gap has been
    split past what a re-space has caught up with. The move must wait
    for the sheet's re-space."""


class FillsOpen(Exception):
    """A re-space refused because the sheet has open fills: a walk's
    cursor holds a key of the old spacing and would land somewhere else
    under the new one."""


class InvalidRowCursor(Exception):
    """A rows cursor this server did not write."""


# Neither alphabet contains a dot (ranks are base 62, ids Crockford
# base 32), so a cursor splits unambiguously.
_CURSOR_SEPARATOR = "."


class RowCursor(NamedTuple):
    """Where a page of rows in sheet order continues from: the last row
    seen, its id and its rank. Self-contained, so the client can hand
    it straight back as the page's `next_cursor` (`wire` / `parse`) and
    the next page needs no lookup."""

    row_id: str
    rank: str

    def wire(self) -> str:
        """The opaque string a client echoes: rank, a dot, id. Neither
        alphabet contains a dot (ranks are base 62, ids Crockford base
        32), so the split is unambiguous."""
        return f"{self.rank}{_CURSOR_SEPARATOR}{self.row_id}"

    @classmethod
    def parse(cls, raw: str) -> RowCursor:
        """Read a cursor a client sent back. Raises InvalidRowCursor for
        anything this server did not write (a bare id, a stale format,
        garbage), which the view answers as a 400."""
        rank, separator, row_id = raw.partition(_CURSOR_SEPARATOR)
        if not separator or not is_valid_ulid(row_id):
            raise InvalidRowCursor(raw)
        try:
            validate_rank(rank)
        except RankError as e:
            raise InvalidRowCursor(raw) from e
        return cls(row_id, rank)


def _clamp_cell(key: str, value: str, *, where: str) -> str:
    """The cell ceiling, at the writer: authored input CLAMPS, never
    rejects (a batch must not fail over one long value), and the clamp
    is LOGGED when it bites, since a cut value is data the user or the
    model wrote that the sheet no longer holds in full."""
    if len(value) <= CELL_MAX_LENGTH:
        return value
    logger.warning("%s: cell %r clamped from %d to %d chars", where, key, len(value), CELL_MAX_LENGTH)
    return value[:CELL_MAX_LENGTH]


def cells_for_storage(
    types: dict[str, str], data: dict[str, str], *, where: str
) -> tuple[dict[str, str], list[CellTypeMismatch]]:
    """THE cell transform every write path funnels through, so none
    restitches it or runs the two steps in a different order: normalize
    each value to its type's canonical form (the contract's normalize_row)
    and clamp it to CELL_MAX_LENGTH (logging a clamp). Returns the values
    to store plus the shape mismatches the caller reacts to per its tier
    (an authored import tolerates them, a machine answer flags them, the
    ingest POST rejects them). The ingest POST also runs this to build the
    rows it publishes, so the bus carries exactly what add_rows will
    store (re-running it on append is idempotent: a canonical value
    re-normalizes unchanged and a clamped one is already at the bound)."""
    normalized, mismatches = normalize_row(types, data)
    stored = {key: _clamp_cell(key, value, where=where) for key, value in normalized.items()}
    return stored, mismatches


@dataclass(frozen=True)
class SomeRows:
    """Rows named by id."""

    ids: tuple[str, ...]


@dataclass(frozen=True)
class AllRowsExcept:
    """Every row of the sheet but the ones to keep."""

    keep: tuple[str, ...]


# What a rows delete acts on, as the service names it (the wire says
# row_ids, or all with keep; the sheet carries the same two shapes).
# "All" is judged under the sheet lock, so it is every row as of that
# moment, a push racing it included only after.
RowSelection = SomeRows | AllRowsExcept


def _chunks(ids: Sequence[str], size: int) -> Iterator[list[str]]:
    """Consecutive slices of the ids, each at most `size` long."""
    for start in range(0, len(ids), size):
        yield list(ids[start : start + size])


class RowsRemoved(NamedTuple):
    """What a rows delete did: the rows that went, and the sheet's
    count after."""

    deleted: int
    row_count: int


class FolderService:
    """An account's folders: places sheets point at, whatever their kind
    (a signal's log sits in a folder like any sheet)."""

    def __init__(self, *, account_id: str, user_id: str) -> None:
        self.account_id = account_id
        self.user_id = user_id

    def _folders(self) -> QuerySet[Folder]:
        return Folder.objects.filter(account_id=self.account_id)

    def _sheets(self) -> QuerySet[Sheet]:
        return Sheet.objects.filter(account_id=self.account_id)

    def create(self, *, label: str) -> Folder:
        # A cap, not paging: the folder GET deliberately ships the whole
        # taxonomy, which is only sane while it is bounded.
        if self._folders().count() >= MAX_FOLDERS:
            raise FoldersFull(f"an account holds at most {MAX_FOLDERS} folders")
        return Folder.objects.create(account_id=self.account_id, user_id=self.user_id, label=label)

    def all(self) -> list[Folder]:
        return list(self._folders().order_by("-id"))

    def get(self, folder_id: str) -> Folder:
        try:
            return self._folders().get(id=folder_id)
        except Folder.DoesNotExist as e:
            raise FolderNotFound(folder_id) from e

    def sheet_counts(self, folder_ids: list[str]) -> dict[str, int]:
        """Sheets per folder, one aggregate query (the wire's sheet_count)."""
        rows = self._sheets().filter(folder_id__in=folder_ids).values_list("folder_id").annotate(n=Count("id"))
        return dict(rows)

    def rename(self, folder: Folder, *, label: str) -> Folder:
        folder.label = label
        folder.save(update_fields=["label", "updated_at"])
        return folder

    def delete(self, folder: Folder) -> None:
        """Delete the folder; its sheets go LOOSE (moved to root), never
        deleted with it: the bucket is taxonomy, the sheets are work."""
        with transaction.atomic():
            # The same folder-row lock move() takes, so a move committed
            # first is seen by the loose-ing update and one committed
            # after finds the folder gone.
            if not self._folders().select_for_update().filter(id=folder.id):
                return
            Sheet.objects.filter(account_id=self.account_id, folder_id=str(folder.id)).update(folder_id="")
            self._folders().filter(id=folder.id).delete()


class SheetService:
    """Account-scoped: every method here reads or writes within one
    account. The one owner-stamping op, create, takes the owner as an
    explicit `owner_id` argument rather than the service carrying a
    user_id it would ignore everywhere else."""

    def __init__(self, *, account_id: str) -> None:
        self.account_id = account_id

    def create(
        self,
        *,
        owner_id: str,
        label: str,
        columns: Sequence[SheetColumn],
        origin: str,
        origin_ref: str = "",
        folder_id: str = "",
        kind: SheetKind = SheetKind.STANDARD,
        autofill: bool = True,
    ) -> Sheet:
        return Sheet.objects.create(
            account_id=self.account_id,
            user_id=owner_id,
            label=label,
            kind=kind,
            autofill=autofill,
            columns=columns,
            origin=origin,
            origin_ref=origin_ref,
            folder_id=folder_id,
        )

    def page(self, *, after_id: str, limit: int, kind: SheetKind | None = None) -> list[Sheet]:
        """The index, newest first: every sheet (the home lists a log with
        the rest), or one kind's (the signals list)."""
        qs = Sheet.objects.filter(account_id=self.account_id).order_by("-id")
        if kind is not None:
            qs = qs.filter(kind=kind)
        if after_id:
            qs = qs.filter(id__lt=after_id)
        return list(qs[:limit])

    def get(self, sheet_id: str) -> Sheet:
        try:
            return Sheet.objects.get(id=sheet_id, account_id=self.account_id)
        except Sheet.DoesNotExist as e:
            raise SheetNotFound(sheet_id) from e

    def rename(self, target: Sheet, *, label: str) -> Sheet:
        if target.kind == SheetKind.LOG:
            raise SheetIsLog(str(target.id))
        return self._rename(target, label=label)

    def rename_log(self, target: Sheet, *, label: str) -> Sheet:
        """A log's sheet renamed, for the log's own service alone (a hosted
        source's listener is renamed beside it)."""
        return self._rename(target, label=label)

    def _rename(self, target: Sheet, *, label: str) -> Sheet:
        target.label = label
        target.save(update_fields=["label", "updated_at"])
        return target

    def set_autofill(self, target: Sheet, *, on: bool) -> Sheet:
        """Whether rows arriving from here on start the entry actions, on
        any kind: rows that arrived while it was off wait for a fill."""
        target.autofill = on
        target.save(update_fields=["autofill", "updated_at"])
        return target

    def move(self, target: Sheet, *, folder_id: str) -> Sheet:
        """Move into a folder ("" = loose). The folder must be the
        account's own; a foreign id reads as missing."""
        with transaction.atomic():
            # Lock the destination: without it a concurrent folder
            # delete can commit between this check and the save, leaving
            # a dangling folder_id.
            if folder_id and not Folder.objects.select_for_update().filter(id=folder_id, account_id=self.account_id):
                raise FolderNotFound(folder_id)
            target.folder_id = folder_id
            target.save(update_fields=["folder_id", "updated_at"])
        return target

    def add_rows(self, target: Sheet, rows: Sequence[IncomingRow]) -> list[SheetRow]:
        """Append rows (each its cells keyed by column keys, and the sender's
        external_id when one was sent), ranked by `_append_ranks` (after
        the last row, or before the first on a log); the count ceiling AND
        the cell clamp live here so every entry path (import, snapshot,
        manual) hits one writer's rules (authored values clamp, never
        reject). A row whose external_id the sheet already holds, or that
        an earlier row of the batch named, is skipped under the sheet lock:
        not created, counted or returned. Returns the created rows (WITH
        ids, a ULID assigned before insert). The
        PRIMITIVE: it writes rows and nothing else. Rows enter a sheet
        through operations/append_rows.py, which calls this and then
        triggers the workflow in one transaction; in production nothing
        else calls this (pinned), so no door can add rows the workflow
        never hears about."""
        if not rows:
            return []
        # Through the shared write-time transform, so a stored value is its
        # type's canonical form (a pasted "1,234" -> "1234"), the same shape
        # the fill write path stores. Authored input TOLERATES a mismatch:
        # the mismatches are ignored (the raw value stores), because an
        # import must never fail a whole batch over one bad cell.
        columns_to_record = {column.key for column in target.columns if isinstance(column, WorkflowColumn)}
        for index, row in enumerate(rows):
            refused = sorted(key for key in row.cells if key in columns_to_record)
            if refused:
                names = ", ".join(repr(key) for key in refused)
                raise ColumnNotWritable(f"row {index}: {names} cannot arrive with a row; automation fills it")
        types = {column.key: column.type for column in target.columns}
        stored_rows: list[IncomingRow] = []
        for row in rows:
            stored, _ = cells_for_storage(types, row.cells, where="add_rows")  # mismatches ignored (tolerate)
            stored_rows.append(replace(row, cells=stored))
        with transaction.atomic():
            # Ranks allocate off the sheet's last (or a log's first) row,
            # so concurrent appends must serialize on the sheet row or the
            # second one collides with the (sheet_id, rank) unique
            # constraint.
            try:
                locked = Sheet.objects.select_for_update().get(id=str(target.id), account_id=self.account_id)
            except Sheet.DoesNotExist as e:
                raise SheetNotFound(str(target.id)) from e
            # Under the sheet lock, so two pushes carrying one id cannot both
            # find it absent: the first lands, the second skips it.
            kept = self._rows_not_held(str(locked.id), stored_rows)
            current = SheetRow.objects.filter(sheet_id=str(locked.id)).count()
            if current + len(kept) > MAX_SHEET_ROWS:
                raise SheetFull(f"a sheet holds at most {MAX_SHEET_ROWS} rows")
            if not kept:
                return []
            created = [
                SheetRow(sheet_id=str(locked.id), rank=rank, data=row.cells, external_id=row.external_id)
                for rank, row in zip(self._append_ranks(locked, len(kept)), kept, strict=True)
            ]
            SheetRow.objects.bulk_create(created, batch_size=1000)
            locked.row_count = current + len(created)
            locked.save(update_fields=["row_count", "updated_at"])
        return created

    @staticmethod
    def _rows_not_held(sheet_id: str, rows: list[IncomingRow]) -> list[IncomingRow]:
        """The rows to write: a row whose id the sheet already holds, or one
        this batch already named, is skipped; a row without an id always
        lands."""
        named = [row.external_id for row in rows if row.external_id]
        # The exclude states the partial index's own condition: the planner
        # proves it from an IN list of at most 100 ids, so without it a
        # larger push scans the sheet's rows under the lock.
        candidates = SheetRow.objects.filter(sheet_id=sheet_id, external_id__in=named).exclude(external_id="")
        held = set(candidates.values_list("external_id", flat=True))
        kept: list[IncomingRow] = []
        for row in rows:
            if row.external_id:
                if row.external_id in held:
                    continue
                held.add(row.external_id)
            kept.append(row)
        return kept

    def _append_ranks(self, locked: Sheet, n: int) -> list[str]:
        """The ranks of `n` rows about to be appended, in the batch's
        order (ids mint in that order too). A standard sheet ranks them
        after its last row. A log ranks them BEFORE its first, the batch's
        last row first, so its sheet order is arrival order, newest first,
        for every reader that pages in sheet order (the grid, a fill's
        walk, the export); move_row refuses a log so it stays that way.
        Arrival is the lock order: ids track it, and two processes'
        clocks can disagree by a millisecond. Called under the sheet
        lock."""
        rows = SheetRow.objects.filter(sheet_id=str(locked.id))
        if locked.kind == SheetKind.LOG:
            first = rows.order_by("rank", "id").values_list("rank", flat=True).first()
            return list(reversed(keys_between(None, first, n)))
        last = rows.order_by("-rank", "-id").values_list("rank", flat=True).first()
        return keys_between(last, None, n)

    def row(self, target: Sheet, row_id: str) -> SheetRow:
        """One row of a sheet, as it reads now. Raises RowNotFound for a
        row the sheet does not have."""
        row = SheetRow.objects.filter(id=row_id, sheet_id=str(target.id)).first()
        if row is None:
            raise RowNotFound(row_id)
        return row

    def lock_rows(self, target: Sheet, row_ids: Sequence[str]) -> None:
        """Hold these rows of the sheet to the end of the caller's
        transaction, in ONE statement in id order: the order every
        writer of many rows takes them in, so two of them wait rather
        than deadlock. A writer that locks a subset first and the rest
        later holds rows out of that order; this goes first."""
        rows = SheetRow.objects.select_for_update().filter(id__in=list(row_ids), sheet_id=str(target.id))
        list(rows.order_by("id").values_list("id", flat=True))

    def rows_by_id(self, target: Sheet, row_ids: Sequence[str]) -> dict[str, SheetRow]:
        """The sheet's rows among these ids, as they read now, keyed by
        id; an id the sheet has no row for is absent."""
        rows = SheetRow.objects.filter(sheet_id=str(target.id), id__in=list(row_ids))
        return {str(row.id): row for row in rows}

    def land_row(self, ctx: LandingContext, landing: RowLanding) -> RowVerdict:
        """One row's landing: see land_rows. Raises RowNotFound for a
        row that is gone."""
        verdicts = self.land_rows(ctx, [landing])
        if landing.row_id not in verdicts:
            raise RowNotFound(landing.row_id)
        return verdicts[landing.row_id]

    def land_rows(self, ctx: LandingContext, landings: Sequence[RowLanding]) -> dict[str, RowVerdict]:
        """THE cell writer, kind-blind, a pipeline over the batch: the
        landings merged by row; the value pass, which lands what each
        write has to land and hands every write back RESOLVED to the
        state it records (each shape answers for itself against what
        the row reported: cells.py); then one ledger upsert of
        those states. A landing of N rows is three statements whatever
        N is, and a value and the record that says what it is can
        never be written apart: the whole landing is one transaction of
        its own (a savepoint inside the caller's, which closes its runs
        after, in the deletes' lock order: SheetRow, SheetCellState,
        NodeRun). One write per cell: two are refused before anything
        is written (CellWrittenTwice). Returns the verdict of each row
        that still exists: a row deleted since its writes were made has
        nothing to land and nothing to record, so it has no verdict, and
        each caller says what that means for its own run."""
        by_row: dict[str, list[CellWrite]] = {}
        for landing in landings:
            by_row.setdefault(landing.row_id, []).extend(landing.writes)
        for row_id, writes in by_row.items():
            seen: set[str] = set()
            twice: list[str] = []
            for write in writes:
                if write.key in seen and write.key not in twice:
                    twice.append(write.key)
                seen.add(write.key)
            if twice:
                raise CellWrittenTwice(row_id, twice)
        with transaction.atomic():
            landed = self._write_values(ctx.sheet_id, by_row)
            # Split by what this landing DID to the cell. A cell it resolved
            # (wrote, refused, or settled with a cause) is restated in full;
            # a cell it found occupied is recorded only if nothing is there,
            # because its timestamp is what a barrier reads as "when did
            # this row complete" and its source is who answered.
            resolved: list[CellRecord] = []
            untouched: list[CellRecord] = []
            for row_id, row in landed.items():
                for state in row.cell_states:
                    record = CellRecord(row_id, state.key, state.state, state.tools, state.detail)
                    bucket = untouched if state.key in row.verdict.occupied else resolved
                    bucket.append(record)
            cell_truth.write_records(
                account_id=self.account_id,
                sheet_id=ctx.sheet_id,
                records=resolved,
                fill_run_id=ctx.fill_run_id,
                source=ctx.source,
            )
            cell_truth.record_unchanged(
                account_id=self.account_id,
                sheet_id=ctx.sheet_id,
                records=untouched,
                fill_run_id=ctx.fill_run_id,
                source=ctx.source,
            )
            return {row_id: row.verdict for row_id, row in landed.items()}

    def _write_values(self, sheet_id: str, by_row: Mapping[str, Sequence[CellWrite]]) -> dict[str, Landed]:
        """The value pass: the sheet rows alone, as one batch, then each
        write resolved. EVERY row of the landing is locked in ONE
        statement (by id, so two batches on the same rows take them in
        the same order), written back in ONE bulk update, and a row
        with no value to land is locked all the same: its writes still
        become ledger records, and the lock is what puts those records
        behind a column or sheet purge instead of racing one.

        The sheet is read AFTER the locks, never before: a column
        DELETE strips its key from every row and purges its records
        while holding those same locks, so a landing that read the
        columns first would wake holding a sheet that still has the
        deleted column and write its value back, with a record no
        purge can reach. What a row may hold is decided from the sheet
        as it is once this call may write to it."""
        to_land = {
            row_id: {write.key: value for write in writes if (value := write.value_to_land()) is not None}
            for row_id, writes in by_row.items()
        }
        verdicts = {row_id: RowVerdict((), (), ()) for row_id in by_row}
        pending = {row_id: cells for row_id, cells in to_land.items() if cells}
        live_columns: set[str] = set()
        columns_to_record: set[str] = set()
        gone: set[str] = set()
        if by_row:
            with transaction.atomic():
                # The hazard this guards is a read-modify-write of each
                # row's data, so the lock is on THOSE ROWS: without it two
                # concurrent fills can both see a cell blank and the later
                # commit clobbers the earlier value. Two fills writing
                # different rows never meet, which is what keeps the
                # worker's pool wide at the terminal write.
                #
                rows = {
                    str(row.id): row
                    for row in SheetRow.objects.select_for_update()
                    .filter(id__in=list(by_row), sheet_id=sheet_id)
                    .order_by("id")
                }
                # Read once the rows are held, so the column set is at
                # least as new as the delete that could have taken one.
                # Before the gone rows are set aside, so a sheet that is
                # gone says so rather than reporting its rows missing.
                try:
                    target = Sheet.objects.get(id=sheet_id, account_id=self.account_id)
                except Sheet.DoesNotExist as e:
                    raise SheetNotFound(sheet_id) from e
                # A row deleted while its writes were in flight (a batch
                # that resolved before the delete) is left out, and the
                # rest of the batch lands: one gone row must not void
                # every other row's landing.
                gone = {row_id for row_id in by_row if row_id not in rows}
                types = {column.key: column.type for column in target.columns}
                live_columns = set(types)
                # Which columns the LEDGER owns: the workflow's, since
                # a node's landing and the barriers and fills that read
                # it are what a record is for. Any other column's values
                # land like any other and its cells never become records.
                columns_to_record = {column.key for column in target.columns if isinstance(column, WorkflowColumn)}
                # A column the sheet no longer has is nothing to write
                # and nothing to report: not written, not occupied, not
                # mismatched. Dropped here so the value pass and the
                # resolve below agree about what this landing touched.
                pending = {
                    row_id: {key: value for key, value in cells.items() if key in live_columns}
                    for row_id, cells in pending.items()
                    if row_id not in gone
                }
                changed: list[SheetRow] = []
                now = timezone.now()
                # EVERY held row, not only those with a value to land: a
                # write with no value over a cell that holds one found it
                # occupied as surely as an answer write-if-blank refused,
                # and its record must say so rather than take the run's
                # cause.
                for row_id, writes in by_row.items():
                    if row_id in gone:
                        continue
                    row = rows[row_id]
                    # row.data is the row's stored cell values, keyed by
                    # column key. Work on a mutable copy: this call's writes
                    # merge in, keys outside it carry through, and the whole
                    # dict is persisted once.
                    row_cells = dict(row.data)
                    cells = pending.get(row_id, {})
                    # Write-if-blank (a DB-state decision, not a shape one):
                    # a cell whose column is currently blank is a
                    # candidate to write, so a machine's value never
                    # destroys a person's. The one writer that may
                    # replace a value is the write that says it
                    # OVERWRITES (the person's own). The candidates run
                    # through the shared write-time transform; this
                    # writer's reaction to a mismatch is to FLAG it
                    # (TYPE_MISMATCH), never reject.
                    overwriting = {write.key for write in writes if write.overwrites}
                    candidates = {
                        key: value
                        for key, value in cells.items()
                        if key in overwriting or not str(row_cells.get(key, "") or "").strip()
                    }
                    stored, mismatches = cells_for_storage(types, candidates, where="land_rows")
                    why_by_key = {mismatch.key: mismatch.why for mismatch in mismatches}
                    written: list[str] = []
                    occupied: list[str] = []
                    mismatched: list[CellMismatch] = []
                    for write in writes:  # column order for the verdicts
                        key = write.key
                        if key not in live_columns:
                            continue
                        if key in candidates and key in why_by_key:
                            mismatched.append(CellMismatch(key=key, why=why_by_key[key]))
                        elif key in overwriting and stored[key] == str(row_cells.get(key, "") or ""):
                            # An overwrite that lands the value already
                            # there changed nothing, and says so: the
                            # row and the record keep their stamps, so
                            # a barrier reads no newer completion and
                            # sends the row nowhere again.
                            occupied.append(key)
                        elif key in candidates:
                            row_cells[key] = stored[key]
                            written.append(key)
                        elif str(row_cells.get(key, "") or "").strip():
                            occupied.append(key)
                    if written:
                        row.data = row_cells
                        row.updated_at = now
                        changed.append(row)
                    verdicts[row_id] = RowVerdict(tuple(written), tuple(occupied), tuple(mismatched))
                if changed:
                    # Only the data column writes; the merge base was read
                    # under the rows' own locks, so keys outside this call's
                    # writes carry through current.
                    SheetRow.objects.bulk_update(changed, ["data", "updated_at"])
        landed: dict[str, Landed] = {}
        for row_id, writes in by_row.items():
            if row_id in gone:
                continue
            verdict = verdicts[row_id]
            # WRITES -> RECORDS, and only these writes make one. A write
            # whose column is GONE would leave a record outliving the
            # purge that already took that column's; one whose column is
            # no workflow column has nothing to record. Both landed
            # their value above and say the rest through the verdict.
            writes_to_record = [write for write in writes if write.key in columns_to_record]
            landed[row_id] = Landed(
                verdict=verdict,
                cell_states=tuple(write.resolve(verdict) for write in writes_to_record),
            )
        return landed

    def rows_page(
        self,
        target: Sheet,
        *,
        after: RowCursor | None = None,
        limit: int,
        until_id: str = "",
        since_id: str = "",
        before_id: str = "",
    ) -> list[SheetRow]:
        """A page of rows in SHEET ORDER after a cursor: ranks are unique
        per sheet, so the keyset is on the rank alone (the id rides the
        cursor to name the row, and breaks no tie). With
        `until_id`, none newer than it (a fill's consent set: the rows
        that existed at the click). The cursor's rank is the truth: a
        keyset needs no row to exist (a walk's cursor row deleted
        mid-walk is fine), and the one thing that rewrites ranks, the
        re-space a deep move queues, waits for the sheet's open fills
        (`respace`), while the sheet's own scroll tolerates the one
        overlapping page it could see. A row moved from below the cursor
        to above it between two pages is not walked, exactly like a row
        appended after the click; one moved the other way is offered
        twice, and the open-run key drops the second. `since_id` and
        `before_id` bound a log's time window by id (ids are time). The
        bounds are filters on every page, so a window returns exactly its
        rows in sheet order; on a log, where sheet order is arrival
        order, they are one run of it."""
        rows = SheetRow.objects.filter(sheet_id=str(target.id))
        if until_id:
            rows = rows.filter(id__lte=until_id)
        if since_id:
            rows = rows.filter(id__gte=since_id)
        if before_id:
            rows = rows.filter(id__lt=before_id)
        if after is not None:
            rows = rows.filter(rank__gt=after.rank)
        return list(rows.order_by("rank", "id")[:limit])

    def move_row(self, target: Sheet, row_id: str, *, after_id: str | None) -> SheetRow:
        """Put the row right after `after_id` (None: at the top). ONE
        write, on the moved row: its new rank is a key between its two
        new neighbours; none at all when it already sits there (a row
        dropped on itself or on the row it follows), so a no-op never
        deepens a key. Under the sheet lock, so two moves into the same
        gap cannot compute the same key. A key past RANK_REBALANCE_LENGTH
        means the gap has been split too many times: the sheet's ranks
        are re-spaced by a job, after this write commits. A log's rows
        never move (LogRowsFixed)."""
        with transaction.atomic():
            locked = Sheet.objects.select_for_update().filter(id=str(target.id), account_id=self.account_id).first()
            if locked is None:
                raise SheetNotFound(str(target.id))
            if locked.kind == SheetKind.LOG:
                raise LogRowsFixed(str(locked.id))
            row = SheetRow.objects.filter(id=row_id, sheet_id=str(locked.id)).first()
            if row is None:
                raise RowNotFound(row_id)
            if after_id == row_id:
                return row
            others = SheetRow.objects.filter(sheet_id=str(locked.id)).exclude(id=row_id)
            if after_id is None:
                before_rank = None
                nxt = others.order_by("rank", "id").only("rank").first()
            else:
                before = others.filter(id=after_id).only("rank").first()
                if before is None:
                    raise RowNotFound(after_id)
                before_rank = before.rank
                nxt = others.filter(rank__gt=before.rank).order_by("rank", "id").only("rank").first()
            # Ranks are unique per sheet, so "already between" is strict.
            above = before_rank is None or before_rank < row.rank
            below = nxt is None or row.rank < nxt.rank
            if above and below:
                return row
            key = key_between(before_rank, nxt.rank if nxt is not None else None)
            if len(key) > RANK_MAX_LENGTH:
                raise RowRankTooDeep(row_id)
            row.rank = key
            row.save(update_fields=["rank", "updated_at"])
            if len(row.rank) > RANK_REBALANCE_LENGTH:
                # The kind imports this service; the edge back is local.
                from ..jobs.rerank import RerankJob

                jobs = JobService(account_id=self.account_id)
                if not jobs.has_open(RerankJob, target_id=str(locked.id)):
                    jobs.enqueue_system(RerankJob(sheet_id=str(locked.id)), target_id=str(locked.id))
        return row

    def respace(self, sheet_id: str) -> None:
        """Re-space the sheet's ranks: the same order, fresh keys with no
        fractional tail. One transaction under the sheet lock, so a move
        cannot interleave a key computed against the old spacing; a
        sheet holds at most MAX_SHEET_ROWS rows, so the lock is held for
        seconds at the worst. Refused (FillsOpen) while the sheet has an
        open fill, checked under the lock: a walk's cursor holds a key
        of the old spacing. A fill started after that check reads its
        first page no earlier than this transaction, and its cursor
        cannot straddle the commit unless that page is read during the
        seconds the lock is held; the walk takes no lock by design.

        The fresh keys are disjoint from the old ones (respace_keys says
        why: the unique index is checked row by row as the write
        proceeds), so no write order can collide."""
        with transaction.atomic():
            locked = Sheet.objects.select_for_update().filter(id=sheet_id, account_id=self.account_id).first()
            if locked is None:
                raise SheetNotFound(sheet_id)
            if fill_progress.open_fills().filter(target_id=sheet_id).exists():
                raise FillsOpen(sheet_id)
            rows = list(SheetRow.objects.filter(sheet_id=sheet_id).order_by("rank", "id").only("id", "rank"))
            if not rows:
                return
            fresh = respace_keys([row.rank for row in rows])
            for row, rank in zip(rows, fresh, strict=True):
                row.rank = rank
            SheetRow.objects.bulk_update(rows, ["rank"], batch_size=FILL_WRITE_BATCH)

    def column_values(self, target: Sheet, *, key: str, limit: int) -> list[str]:
        """One column's non-empty values in sheet order (the use-time
        read behind seeding: the CALLER interprets them). Walks the rows
        server-side so a 25k-row sheet never round-trips to the browser
        just to extract a column."""
        out: list[str] = []
        after: RowCursor | None = None
        while len(out) < limit:
            rows = self.rows_page(target, after=after, limit=1000)
            if not rows:
                break
            after = RowCursor(str(rows[-1].id), rows[-1].rank)
            for row in rows:
                value = str(row.data.get(key, "") or "").strip()
                if value:
                    out.append(value)
                    if len(out) >= limit:
                        break
        return out

    def delete_rows(self, target: Sheet, selection: RowSelection) -> RowsRemoved:
        """Delete the selected rows with their cell states and their
        webhook runs, and recount the sheet, in one transaction under
        the sheet lock (the lock an append takes, so a push racing this
        waits and lands after it, and "all" is every row as of the
        lock; a landing locks the ROW, so one in flight on a row commits
        before the delete takes it, and a later one finds it gone). A
        page at a time, each page in the deletes' lock order, the one a
        landing takes: SheetRow, then SheetCellState, then NodeRun. The
        rows' fill-backed and autofill runs are left alone (the sheet
        delete purges fills whole, with their runs; a row's run is the
        claimed task's to settle: it finds its row gone and settles
        ROW_MISSING). An id the sheet does not have deletes nothing."""
        with transaction.atomic():
            locked = Sheet.objects.select_for_update().filter(id=str(target.id), account_id=self.account_id).first()
            if locked is None:
                raise SheetNotFound(str(target.id))
            sheet_rows = SheetRow.objects.filter(sheet_id=str(locked.id))
            # Exhaustive on purpose: a selection shape this delete has no
            # rule for raises, and nothing is queried until a rule names
            # the rows. The one default a delete must never fall through
            # to is the whole sheet. Named rows are walked in chunks of
            # the ids themselves (a list the size of the sheet is many
            # small statements, never one IN list repeated per page);
            # all-but walks the sheet by keyset.
            match selection:
                case SomeRows(ids):
                    pages = _chunks(sorted(set(ids)), FILL_WRITE_BATCH)
                case AllRowsExcept(keep):
                    pages = iter_id_pages(sheet_rows.exclude(id__in=keep), batch=FILL_WRITE_BATCH)
                case _:
                    raise RowSelectionUnsupported(selection)
            deleted = 0
            for page in pages:
                removed, _by_model = SheetRow.objects.filter(id__in=page, sheet_id=str(locked.id)).delete()
                cell_truth.purge_rows(str(locked.id), page)
                webhook_runs.purge_for_rows(str(locked.id), page)
                deleted += removed
            locked.row_count = SheetRow.objects.filter(sheet_id=str(locked.id)).count()
            locked.save(update_fields=["row_count", "updated_at"])
        return RowsRemoved(deleted=deleted, row_count=locked.row_count)

    def clear_cells(self, target: Sheet, keys_by_row: Mapping[str, Sequence[str]]) -> set[str]:
        """Empty cells of many rows: their values and their records go,
        so each reads as never attempted (an AI cell is left to fill
        again, and nothing runs it until the user asks). In the landing's
        lock order (the SheetRows by id, then their records), and in a
        fixed number of statements however many rows. A caller that
        then lands more rows than it cleared takes them all first
        (`lock_rows`), or it holds rows out of id order. Returns the ids
        the sheet has no row for; nothing to clear is no statement."""
        if not keys_by_row:
            return set()
        sheet_id = str(target.id)
        with transaction.atomic():
            rows = list(
                SheetRow.objects.select_for_update().filter(id__in=list(keys_by_row), sheet_id=sheet_id).order_by("id")
            )
            now = timezone.now()
            changed: list[SheetRow] = []
            for row in rows:
                removed = [key for key in keys_by_row[str(row.id)] if row.data.pop(key, None) is not None]
                if removed:
                    row.updated_at = now
                    changed.append(row)
            if changed:
                SheetRow.objects.bulk_update(changed, ["data", "updated_at"])
            found = {str(row.id) for row in rows}
            cell_truth.purge_cells(sheet_id, {row_id: keys for row_id, keys in keys_by_row.items() if row_id in found})
        return set(keys_by_row) - found

    def delete_row(self, target: Sheet, row_id: str) -> None:
        """One row by id, through the rows delete. Raises RowNotFound
        when the sheet has no such row."""
        removed = self.delete_rows(target, SomeRows((row_id,)))
        if removed.deleted == 0:
            raise RowNotFound(row_id)

    def delete(self, target: Sheet) -> None:
        """Delete the sheet with its rows, fills, tasks, cell states, and
        workflow (nodes and paths) in one transaction (the service owns
        child cleanup; no
        cascades in this codebase, so anything left behind is orphaned
        forever and a live orphaned fill would hold one of the
        account's fill slots with nothing visible to cancel). A log is
        refused (`SheetIsLog`): its sources (signals.SignalSource) are the
        signals app's children, not this service's, so the log's own
        service deletes its sheet (`delete_log`) and its sources together."""
        if target.kind == SheetKind.LOG:
            raise SheetIsLog(str(target.id))
        self._delete(target)

    def delete_log(self, target: Sheet) -> None:
        """A log's sheet deleted, for the log's own service alone (its sources
        and listener go beside it)."""
        self._delete(target)

    def _delete(self, target: Sheet) -> None:
        with transaction.atomic():
            # Locked, not exists(): add_rows holds the Sheet row while it
            # inserts, so the delete must wait for it or the row cleanup
            # runs BEFORE the insert commits, orphaning rows forever (no
            # cascades). Also account-scoped: callers pre-scope, but the
            # service must not rely on that.
            if not Sheet.objects.select_for_update().filter(id=target.id, account_id=self.account_id):
                return
            fills = fill_progress.fill_jobs().filter(target_id=str(target.id))
            # ROWS FIRST, then their truth, then the queue, because that
            # is the order a landing takes them: land_rows locks the
            # SheetRow and writes its SheetCellState records, then the
            # task settle writes the NodeRun, all in one transaction.
            # Deleting in another order is an ABBA deadlock against any
            # fill running on this sheet, which Postgres resolves by
            # aborting one side: a 500 on the delete, or a burned row
            # attempt. Rows vanishing first is already a state the
            # worker handles (RowNotFound resolves the fill CANCELLED,
            # never failed).
            SheetRow.objects.filter(sheet_id=str(target.id)).delete()
            cell_truth.purge_sheet(str(target.id))
            # Bounded by the PARENT key alone, deliberately. The
            # account column is denormalized defence in depth for
            # READS; on a purge it is a liability, because a task whose
            # copy of it is blank would outlive the sheet forever, and
            # the fills queryset that produced these ids is already
            # sheet-scoped under an account-scoped lock.
            NodeRun.objects.filter(fill_run_id__in=[str(i) for i in fills.values_list("id", flat=True)]).delete()
            # The sheet's webhook runs go the same way, by sheet id: no
            # picker ever finds one through its row, so unlike an
            # autofill run it cannot retire itself.
            webhook_runs.purge_for_sheet(str(target.id))
            # The columns' ephemeral agents die with the columns that
            # owned them: nothing else can reach them once the fills are
            # gone, and they are excluded from the roster and its cap,
            # so a survivor is litter no surface can ever show. The ids
            # come from the FILL jobs, which are sheet-scoped and current;
            # the caller's `target` may be a snapshot taken before the
            # column it is about to delete even existed.
            AgentService(account_id=self.account_id).delete_ephemeral(
                [consent.agent_id for _fill_run_id, consent in fill_progress.iter_consents(fills)]
            )
            # The fill-backed runs went first (they point at nodes). This
            # sheet's autofill runs are NOT purged: they carry sheet_id and a
            # node_id the next line orphans, and a claimed one finds its row
            # gone and settles ROW_MISSING before it reaches the node (the
            # autofill provisioner picks READY tasks globally, which is what
            # still claims them). The workflow is sheet-owned, so it is purged here
            # and nowhere else; the preview node has no workflow and is
            # untouched.
            # Its preview runs carry no sheet and no fill, so nothing here
            # reaches them either; the cron prunes them by age.
            WorkflowService(account_id=self.account_id).delete_for_sheet(str(target.id))
            # Every job of the sheet's goes with it, by target: the fills,
            # a webhook backfill, a re-space (one delete; a tick holding
            # one of them finds no sheet on its next slice and ends, its
            # settle missing on the deleted row).
            JobService(account_id=self.account_id).delete_for_target(str(target.id))
            Sheet.objects.filter(id=target.id, account_id=self.account_id).delete()
