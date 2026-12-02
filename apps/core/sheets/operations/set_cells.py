"""A person setting cells, on one row or many: the values land through the cell
writer as the person's own writes (they replace what is there), and
the workflow is told, in ONE transaction, so a hand-filled cell on an
AI column completes a barrier the same way a run's answer would and no
door can forget the second half. Told to COMPLETE, never to advance:
an edit is one cell of a row that may still be being edited, so the
node behind the edited column is not run off it; the person asks for
that run.

A blank value CLEARS the cell: its value and its record go, so it reads
as never attempted (an AI cell is left to fill again; nothing runs it
until the person asks). A clear completes nothing.

A person's value is never flagged on the cell: a machine's mismatched
answer is recorded and the row moves on, but a person is handed the
reason and keeps the cell they had. On one row that is a refusal
(CellTypeRefused, the editor keeping the draft).

Many rows at once (a pasted block, a cleared range) are ONE write: one
request, one transaction. A column no person can set refuses all of it.
Two outcomes leave the rest standing: a value outside its column's type
is skipped and reported, its row's other cells landing, and a row gone
since it was asked for is reported as missing."""

from __future__ import annotations

from dataclasses import dataclass

from django.db import transaction

from openbower_schema.sheets import AiColumn, PlainColumn

from ..cells import CellMismatch, CellWrite, LandingContext, RowLanding, RowVerdict, TypedWrite
from ..constants import CellSource
from ..models import Sheet, SheetRow
from ..services.sheets import (
    CellColumnUnknown,
    CellImmutable,
    CellNotWritable,
    CellTypeRefused,
    RowNotFound,
    SheetService,
)
from ..services.workflow_reactions import WorkflowReactions


@dataclass
class SetCellsReport:
    """What one write did: the row as it now reads, and the runs the
    workflow queued because of it."""

    row: SheetRow
    queued: int


@dataclass(frozen=True)
class SkippedCell:
    """A cell a many-row write skipped: its value is outside the
    column's type. The detail is the sentence a single write raises."""

    row_id: str
    column_key: str
    detail: str


@dataclass
class SetRowsCellsReport:
    """What a many-row write did: the rows written, as they now read and
    in the order asked; the cells skipped for their type; the rows that
    were gone; and
    the runs the workflow queued."""

    rows: list[SheetRow]
    skipped: list[SkippedCell]
    missing: list[str]
    queued: int


class _Mismatched(Exception):
    """A landing found values outside their columns' types; raised inside
    the batch's transaction so nothing of it is written."""

    def __init__(self, by_row: dict[str, tuple[CellMismatch, ...]]) -> None:
        super().__init__("mismatched")
        self.by_row = by_row


@dataclass(frozen=True)
class _Batch:
    """Rows' cells split the way the writers take them: the keys a blank
    clears, and the values to land."""

    clears: dict[str, list[str]]
    landings: list[RowLanding]


def _check_columns(columns: dict, keys) -> None:
    """Raises CellColumnUnknown, CellNotWritable or CellImmutable for a
    key no person can set a value in."""
    for key in keys:
        column = columns.get(key)
        if column is None:
            raise CellColumnUnknown(key)
        # Named kinds, never "all but one": a kind added later takes
        # no value until it says it does.
        if not isinstance(column, PlainColumn | AiColumn):
            raise CellNotWritable(column_label=column.label)
        if column.immutable:
            raise CellImmutable(column_label=column.label)


def _split(cells_by_row: dict[str, dict[str, str]]) -> _Batch:
    """A blank clears its cell; anything else is a value to land. Every
    row gets a landing, a row of clears alone included: the landing is
    what locks it and says whether it is still there."""
    clears: dict[str, list[str]] = {}
    landings: list[RowLanding] = []
    for row_id, cells in cells_by_row.items():
        writes: list[CellWrite] = []
        for key, value in cells.items():
            if value.strip():
                writes.append(TypedWrite(key, value))
            else:
                clears.setdefault(row_id, []).append(key)
        landings.append(RowLanding(row_id, writes))
    return _Batch(clears=clears, landings=landings)


def _refuse_misfits(verdicts: dict[str, RowVerdict]) -> None:
    """The ONE type check is the landing's, under the rows' locks against
    the sheet as it is then. It reports a mismatch rather than raising (a
    machine's answer is flagged and the row moves on); a person's is
    refused here, and the raise rolls the landing back."""
    mismatched = {row_id: verdict.mismatched for row_id, verdict in verdicts.items() if verdict.mismatched}
    if mismatched:
        raise _Mismatched(mismatched)


def _write_rows(
    sheets: SheetService, ctx: LandingContext, target_sheet: Sheet, cells_by_row: dict[str, dict[str, str]]
) -> tuple[dict[str, RowVerdict], set[str]]:
    """Every row's clears in one batch, then every row's values in one
    landing, so the statements do not grow with the rows. Returns the
    verdict of each row written and the ids of the rows that were gone
    (deleted since they were asked for).

    Its own transaction (a savepoint inside the caller's): a value
    outside its column's type is only known once the landing has
    written, so the raise of _Mismatched is what undoes the clears and
    the landing, and nothing of the batch outlives it."""
    batch = _split(cells_by_row)
    with transaction.atomic():
        gone_before = sheets.clear_cells(target_sheet, batch.clears)
        still_here = [landing for landing in batch.landings if landing.row_id not in gone_before]
        verdicts = sheets.land_rows(ctx, still_here)
        _refuse_misfits(verdicts)
    gone = {row_id for row_id in cells_by_row if row_id not in verdicts}
    return verdicts, gone


def _skips(mismatched: _Mismatched, columns: dict) -> list[SkippedCell]:
    """Each misfit as the sentence a one-row write would raise for it."""
    skips: list[SkippedCell] = []
    for row_id, mismatches in mismatched.by_row.items():
        for mismatch in mismatches:
            label = columns[mismatch.key].label
            sentence = str(CellTypeRefused(column_label=label, why=mismatch.why))
            skips.append(SkippedCell(row_id=row_id, column_key=mismatch.key, detail=sentence))
    return skips


def _without(cells_by_row: dict[str, dict[str, str]], skips: list[SkippedCell]) -> dict[str, dict[str, str]]:
    """The rows' cells less the skipped ones."""
    skipped = {(skip.row_id, skip.column_key) for skip in skips}
    return {
        row_id: {key: value for key, value in cells.items() if (row_id, key) not in skipped}
        for row_id, cells in cells_by_row.items()
    }


def _complete_barriers(account_id: str, target_sheet: Sheet, columns: dict, verdicts: dict[str, RowVerdict]) -> int:
    """Tell the workflow once per node whose AI columns were written, for
    every row that wrote one: the barriers waiting on its path may now be
    complete. Told to complete, never to advance (see the module doc). A
    plain column is on no path. Returns the runs queued."""
    rows_by_node: dict[str, list[str]] = {}
    for row_id, verdict in verdicts.items():
        for key in verdict.written:
            column = columns[key]
            if isinstance(column, AiColumn):
                rows_by_node.setdefault(column.node_id, []).append(row_id)
    reactions = WorkflowReactions(account_id=account_id)
    queued = 0
    for node_id, row_ids in sorted(rows_by_node.items()):
        unique = sorted(set(row_ids))
        queued += reactions.complete(sheet_id=str(target_sheet.id), row_ids=unique, from_node_id=node_id)
    return queued


class SetRowsCellsOperation:
    """Cells on any number of rows in ONE transaction (see the module
    doc), in a fixed number of statements however many rows.
    `refuse_misfits` is the one-row editor's terms: a value outside its
    column's type refuses the whole write (the editor keeps the draft)
    rather than being skipped and reported."""

    def __init__(
        self,
        *,
        account_id: str,
        target_sheet: Sheet,
        rows: list[tuple[str, dict[str, str]]],
        refuse_misfits: bool = False,
    ) -> None:
        self.account_id = account_id
        self.target_sheet = target_sheet
        self.rows = [(row_id, dict(cells)) for row_id, cells in rows]
        self.refuse_misfits = refuse_misfits

    def run(self) -> SetRowsCellsReport:
        """Raises CellColumnUnknown, CellNotWritable or CellImmutable,
        writing nothing, when any row names a column no person can set,
        and CellTypeRefused for a misfit when misfits are refused. A
        misfit otherwise is reported and skipped; a row that is gone is
        reported as missing; the rest lands."""
        columns = {column.key: column for column in self.target_sheet.columns}
        for _, cells in self.rows:
            _check_columns(columns, cells)
        ctx = LandingContext(sheet_id=str(self.target_sheet.id), source=CellSource.MANUAL, fill_run_id=None)
        sheets = SheetService(account_id=self.account_id)
        cells_by_row = dict(self.rows)
        skipped: list[SkippedCell] = []
        with transaction.atomic():
            # Every row first, in id order: the clears lock only the rows
            # with a blank and the landing all of them, which would take
            # rows out of order and deadlock a concurrent many-row writer
            # (a fill's landing). Held here, the locks also outlive the
            # savepoint a misfit rolls back, so the second pass sees the
            # rows the first one did.
            sheets.lock_rows(self.target_sheet, list(cells_by_row))
            try:
                verdicts, gone = _write_rows(sheets, ctx, self.target_sheet, cells_by_row)
            except _Mismatched as e:
                if self.refuse_misfits:
                    _, mismatches = next(iter(e.by_row.items()))
                    first = mismatches[0]
                    raise CellTypeRefused(column_label=columns[first.key].label, why=first.why) from e
                # Once more without them: everything left already passed.
                skipped = _skips(e, columns)
                verdicts, gone = _write_rows(sheets, ctx, self.target_sheet, _without(cells_by_row, skipped))
            queued = _complete_barriers(self.account_id, self.target_sheet, columns, verdicts)
            found = sheets.rows_by_id(self.target_sheet, list(verdicts))
        rows = [found[row_id] for row_id, _ in self.rows if row_id in found]
        missing = [row_id for row_id, _ in self.rows if row_id in gone]
        return SetRowsCellsReport(rows=rows, skipped=skipped, missing=missing, queued=queued)


class SetCellsOperation:
    """One row: the many-row write of a single row on the editor's terms,
    a misfit refusing the whole write and a gone row raising."""

    def __init__(self, *, account_id: str, target_sheet: Sheet, row_id: str, cells: dict[str, str]) -> None:
        self.account_id = account_id
        self.target_sheet = target_sheet
        self.row_id = row_id
        self.cells = dict(cells)

    def run(self) -> SetCellsReport:
        """Raises CellColumnUnknown for a key the sheet has no column
        for, CellNotWritable for a column that holds no value a person
        can set, CellTypeRefused for a value outside the column's type,
        and RowNotFound for a row that is gone. A blank value clears its
        cell. Nothing is written when anything is refused."""
        report = SetRowsCellsOperation(
            account_id=self.account_id,
            target_sheet=self.target_sheet,
            rows=[(self.row_id, self.cells)],
            refuse_misfits=True,
        ).run()
        if report.missing:
            raise RowNotFound(self.row_id)
        return SetCellsReport(row=report.rows[0], queued=report.queued)
