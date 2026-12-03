"""Install-wide counts for the telemetry heartbeat: what arrived and ran
in a window, in numbers and kinds only, never a value, a label or a
key. Every count is a range between the window's two marks on a primary
key, so none reads a table whole and consecutive windows never count a
row twice. Global on purpose (a heartbeat has no account)."""

from __future__ import annotations

from datetime import datetime

from django.db.models import Count

from openbower_kernel.fields import min_ulid_at

from ..models import NodeRun, SheetCellState, SheetRow


def _counts(rows, field: str) -> dict[str, int]:
    return {row[field]: row["n"] for row in rows}


def _between(start: datetime, end: datetime) -> dict[str, str]:
    """The id range of rows born in [start, end)."""
    return {"id__gte": min_ulid_at(start), "id__lt": min_ulid_at(end)}


class SheetUsageGlobal:
    @staticmethod
    def rows_added_between(start: datetime, end: datetime) -> int:
        return SheetRow.objects.filter(**_between(start, end)).count()

    @staticmethod
    def cells_by_state_between(start: datetime, end: datetime) -> dict[str, int]:
        """Cells first recorded in a window, by what the fill made of them
        (filled, unverified, no_evidence...). A refill rewrites an older
        record, so it does not count again."""
        rows = SheetCellState.objects.filter(**_between(start, end)).values("state").annotate(n=Count("id"))
        return _counts(rows, "state")

    @staticmethod
    def runs_by_status_between(start: datetime, end: datetime) -> dict[str, int]:
        """Node runs created in a window, by their status now."""
        rows = NodeRun.objects.filter(**_between(start, end)).values("status").annotate(n=Count("id"))
        return _counts(rows, "status")


class SheetUsageService:
    Global = SheetUsageGlobal
