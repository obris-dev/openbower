"""Account-scoped READS of cell state: the one place the tenancy filter
over SheetCellState is written, so no reader restates it. The writer is
cell_truth; reads keyed by fill run rather than by sheet stay with the
fill service (a run id is not a tenancy axis).

Every reader yields tuples in the shape its one consumer needs, and
carries the filter that consumer would otherwise write by hand."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime

from django.db import models
from django.db.models import QuerySet

from ..cells import CellDetail
from ..constants import StoredCellState
from ..models import SheetCellState


class CellStateService:
    def __init__(self, *, account_id: str) -> None:
        self.account_id = account_id

    def _scoped(
        self,
        sheet_id: str,
        *,
        row_ids: Iterable[str] | None = None,
        column_keys: Iterable[str] | None = None,
    ) -> QuerySet[SheetCellState]:
        scoped = SheetCellState.objects.filter(account_id=self.account_id, sheet_id=sheet_id)
        if row_ids is not None:
            scoped = scoped.filter(row_id__in=list(row_ids))
        if column_keys is not None:
            scoped = scoped.filter(column_key__in=list(column_keys))
        return scoped

    def iter_states(
        self, sheet_id: str, *, row_id: str, column_keys: Iterable[str]
    ) -> Iterator[tuple[str, str, datetime]]:
        """(column key, state, updated at) for one row's records on some
        columns. Raw: a clean filled record is present here, unlike the
        wire reader, which drops it. Ordered by key, so a body built
        from it is byte-stable between two identical sends."""
        yield from (
            self._scoped(sheet_id, row_ids=[row_id], column_keys=column_keys)
            .order_by("column_key")
            .values_list("column_key", "state", "updated_at")
        )

    def iter_records(
        self, sheet_id: str, *, row_ids: Iterable[str], column_keys: Iterable[str]
    ) -> Iterator[tuple[str, str, str, datetime]]:
        """(row id, column key, state, updated at) for a page of rows on
        some columns, raw: what a processor's per-page judgement groups
        per row (completion for a webhook)."""
        yield from (
            self._scoped(sheet_id, row_ids=row_ids, column_keys=column_keys).values_list(
                "row_id", "column_key", "state", "updated_at"
            )
        )

    def attempted_row_ids(self, sheet_id: str, *, row_ids: Iterable[str], column_keys: Iterable[str]) -> set[str]:
        """The rows on this page that EVERY one of the columns has a
        record for: a cell the landing has resolved once (filled, a
        model's verdict, or an infrastructure failure) is attempted, and
        a node that fills these columns owes such a row nothing until
        the user asks again. Every column, not any: a node's run records
        all of its columns at once, so a row with a record in some of
        them was filled by hand in those, or a person cleared the others,
        and the node still owes it the rest (its run leaves the cells
        holding a value as they are). One
        read per page, the record being the truth."""
        # The filter keeps a row's records to these keys, so a row whose
        # distinct keys number the whole set has one for every key: the
        # one-query form of "has all of them". A set, so a repeated key
        # cannot inflate the number a row has to reach.
        keys = set(column_keys)
        records = self._scoped(sheet_id, row_ids=row_ids, column_keys=keys)
        attempted = (
            records.values("row_id")
            .annotate(recorded=models.Count("column_key", distinct=True))
            .filter(recorded=len(keys))
            .values_list("row_id", flat=True)
        )
        return {str(row_id) for row_id in attempted}

    def record_of(self, sheet_id: str, *, row_id: str, column_key: str) -> SheetCellState | None:
        """One cell's record, or None for a cell no writer has reached."""
        return self._scoped(sheet_id, row_ids=[row_id], column_keys=[column_key]).first()

    def iter_recorded(
        self, sheet_id: str, *, row_ids: Iterable[str], column_keys: Iterable[str]
    ) -> Iterator[tuple[str, str, str, dict, CellDetail | None]]:
        """(row id, column key, state, tools, detail) for a page of rows, minus
        the pre-tools clean filled records the wire never shows. DB-side
        narrowing only: a clean run records {"web_search": "open"},
        never {}, so the consumer's Python guard stays the rule."""
        yield from (
            self._scoped(sheet_id, row_ids=row_ids, column_keys=column_keys)
            .exclude(state=StoredCellState.FILLED, tools={})
            .values_list("row_id", "column_key", "state", "tools", "detail")
        )

    def iter_counts_by_column(self, sheet_id: str, *, column_keys: Iterable[str]) -> Iterator[tuple[str, str, int]]:
        """(column key, state, count) across the whole sheet."""
        yield from (
            self._scoped(sheet_id, column_keys=column_keys)
            .values_list("column_key", "state")
            .annotate(n=models.Count("id"))
        )
