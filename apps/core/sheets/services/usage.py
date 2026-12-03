"""Install-wide counts for the telemetry heartbeat: how much the sheets
hold and what ran lately, in numbers and kinds only, never a value, a
label or a key. Global on purpose (a heartbeat has no account)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from django.db.models import Count, Sum

from openbower_kernel.fields import min_ulid_at

from ..models import NodeRun, Sheet, SheetCellState, SheetRow


def _counts(rows, field: str) -> dict[str, int]:
    return {row[field]: row["n"] for row in rows}


class SheetUsageGlobal:
    @staticmethod
    def accounts() -> int:
        """Accounts that hold a sheet: the install's working accounts."""
        return Sheet.objects.values("account_id").distinct().count()

    @staticmethod
    def sheets() -> int:
        return Sheet.objects.count()

    @staticmethod
    def rows() -> int:
        total = Sheet.objects.aggregate(total=Sum("row_count"))["total"]
        return total or 0

    @staticmethod
    def columns_by_kind() -> dict[str, int]:
        """Every sheet's columns, by kind (plain, ai, webhook)."""
        kinds: Counter[str] = Counter()
        for columns in Sheet.objects.values_list("columns", flat=True).iterator():
            for column in columns:
                kinds[column.kind] += 1
        return dict(kinds)

    @staticmethod
    def rows_added_since(since: datetime) -> int:
        return SheetRow.objects.filter(id__gte=min_ulid_at(since)).count()

    @staticmethod
    def cells_by_state_since(since: datetime) -> dict[str, int]:
        """Cells a fill settled since a moment, by what it made of them
        (filled, unverified, no_evidence...). A refill rewrites the
        record, so the moment is its last write, not its birth."""
        rows = SheetCellState.objects.filter(updated_at__gte=since).values("state").annotate(n=Count("id"))
        return _counts(rows, "state")

    @staticmethod
    def runs_by_status_since(since: datetime) -> dict[str, int]:
        """Node runs started since a moment, by status."""
        rows = NodeRun.objects.filter(id__gte=min_ulid_at(since)).values("status").annotate(n=Count("id"))
        return _counts(rows, "status")


class SheetUsageService:
    Global = SheetUsageGlobal
