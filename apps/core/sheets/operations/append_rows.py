"""THE way rows enter a sheet, whoever brings them: a push, a person
adding rows, an import, a snapshot. The rows land through the sheet
service's primitive AND the workflow is told of the ones that hold
something, in ONE transaction, so a row holding a value never exists
with no work queued to fill it and no door can forget the second
half. The primitive (SheetService.add_rows) is called by nothing else
in production; a pin holds that.

Every door triggers, on purpose: a sheet that has no agent node yet
(a fresh import, a snapshot) is a no-op trigger, and a sheet that has
one is exactly the case where an arriving row must be judged.

A row that arrives BLANK (every cell empty: the sheet's add-rows
control makes such rows to be typed into) is created, counted and
ranked but not offered: nothing has arrived for an entry agent to
read, and a run on it would burn a model call to land a diagnosis and
count the row as attempted. It is offered when a person asks for a
column to fill (a fill whose prompt reads columns skips it as BLOCKED
until it holds something); an edit starts nothing, by the standing
rule.

Every caller names where its rows come from (`source`, a RowSource), and
each sheet kind takes only the sources APPENDS_FROM declares for it: a
LOG takes a signal's rows only, and a standard sheet anything but those
(SheetNotAppendable otherwise). A sheet whose `autofill` is off
lands the rows without the trigger, whichever door brought them: nothing
is queued for them, and a person fills them. The flag is read under the
lock the primitive takes, so a switch flipped mid-append decides the
whole batch one way. A row naming an external_id the sheet already holds
is skipped by the primitive under that same lock, and not counted.

A cell keyed to no column is skipped, from every source, so no row stores
a key the sheet does not have. A cell keyed to a workflow column is
refused (ColumnNotWritable) where the caller is answered by the append
itself, and skipped for BACKGROUND_SOURCES, whose sender was answered
before the append and hears nothing after it."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace

from django.core.exceptions import ImproperlyConfigured
from django.db import transaction

from ..constants import IngestErrorCode, RowSource, SheetKind
from ..models import Sheet, SheetRow
from ..placement import ColumnPlacement
from ..rows import IncomingRow
from ..services.sheets import SheetService
from ..services.workflow_reactions import WorkflowReactions

# Which sources each sheet kind takes rows from. Every kind declares its
# own (validate_appends_from, at boot), so a new kind is never appendable
# from everywhere by omission.
APPENDS_FROM: dict[SheetKind, frozenset[RowSource]] = {
    SheetKind.STANDARD: frozenset({RowSource.MANUAL, RowSource.PUSH, RowSource.IMPORT}),
    SheetKind.LOG: frozenset({RowSource.SIGNAL}),
}


# Sources whose rows are appended in the background, after their sender was
# answered: a push off the bus (checked before its 202, so a workflow key
# reaching the append arrived because the columns changed since) and the
# signal poller. A refusal here would drop the batch with no one to tell.
BACKGROUND_SOURCES: frozenset[RowSource] = frozenset({RowSource.PUSH, RowSource.SIGNAL})

logger = logging.getLogger(__name__)


class SheetNotAppendable(Exception):
    """An append refused by where its rows come from (APPENDS_FROM)."""

    code = IngestErrorCode.NOT_APPENDABLE

    def __init__(self, sheet_id: str, *, kind: SheetKind, source: RowSource) -> None:
        if kind == SheetKind.LOG and source == RowSource.PUSH:
            detail = f"a signal's rows arrive from its sources; a custom signal takes pushes at /v1/signals/{sheet_id}/ingest"
        elif kind == SheetKind.LOG:
            detail = "a signal's rows arrive from its sources; add rows to a sheet instead"
        else:
            detail = f"this sheet does not take rows from {source}"
        super().__init__(detail)
        self.sheet_id = sheet_id
        self.kind = kind
        self.source = source


def require_appendable(target_sheet: Sheet, *, source: RowSource) -> None:
    """The one rule for who may append (APPENDS_FROM). The operation checks
    it, and an endpoint whose append happens later (a push) checks it
    first too."""
    kind = SheetKind(target_sheet.kind)
    if source not in APPENDS_FROM[kind]:
        raise SheetNotAppendable(str(target_sheet.id), kind=kind, source=source)


def validate_appends_from() -> None:
    """The boot gate: every sheet kind declares the sources it takes."""
    missing = sorted(kind.value for kind in SheetKind if kind not in APPENDS_FROM)
    if missing:
        raise ImproperlyConfigured(f"sheet kinds {missing!r} declare no row sources in APPENDS_FROM")


@dataclass
class AppendReport:
    """What one append did: the rows created (with ids, for a caller
    that keys on them) and the runs the trigger queued for them."""

    created: list[SheetRow]
    queued: int

    @property
    def added(self) -> int:
        return len(self.created)


class AppendRowsOperation:
    def __init__(
        self,
        *,
        account_id: str,
        target_sheet: Sheet,
        rows: Sequence[IncomingRow],
        source: RowSource,
    ) -> None:
        self.account_id = account_id
        self.target_sheet = target_sheet
        self.rows = list(rows)
        self.source = source

    def run(self) -> AppendReport:
        """Raises SheetNotAppendable when the source does not fit the sheet
        (require_appendable), and the sheet service's SheetNotFound /
        SheetFull as they are: each door answers them in its own voice."""
        require_appendable(self.target_sheet, source=self.source)
        rows = _placeable_rows(self.target_sheet, self.rows, source=self.source)
        with transaction.atomic():
            created = SheetService(account_id=self.account_id).add_rows(self.target_sheet, rows)
            arrived = [row for row in created if _holds_something(row)]
            if not arrived:
                return AppendReport(created=created, queued=0)
            # Locked here (the primitive's lock, taken again in the same
            # transaction), so a switch flipped mid-append decides the whole
            # batch one way.
            locked = Sheet.objects.select_for_update().filter(id=str(self.target_sheet.id), account_id=self.account_id)
            autofill = locked.values_list("autofill", flat=True).get()
            if not autofill:
                return AppendReport(created=created, queued=0)
            queued = WorkflowReactions(account_id=self.account_id).trigger(self.target_sheet, arrived)
        return AppendReport(created=created, queued=queued)


def _placeable_rows(target_sheet: Sheet, rows: list[IncomingRow], *, source: RowSource) -> list[IncomingRow]:
    """Each row without the cells it cannot carry: a key no column holds,
    and, from a background source, a workflow column's key. A workflow key
    from any other source is kept, for the primitive to refuse. A row left
    with no cells still lands, its external_id standing."""
    placement = ColumnPlacement.of(target_sheet)
    background = source in BACKGROUND_SOURCES
    placeable: list[IncomingRow] = []
    skipped: set[str] = set()
    for row in rows:
        placed = placement.place(row.cells)
        dropped = set(placed.missing)
        if background:
            dropped.update(placed.workflow)
        skipped.update(dropped)
        placeable.append(replace(row, cells={key: value for key, value in row.cells.items() if key not in dropped}))
    if skipped:
        logger.info("append to sheet %s from %s skipped columns %s", target_sheet.id, source, sorted(skipped))
    return placeable


def _holds_something(row: SheetRow) -> bool:
    """A row with at least one non-blank cell: the one kind the
    workflow is told about."""
    return any(str(value or "").strip() for value in row.data.values())
