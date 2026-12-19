"""Which of a delivered row's cells a sheet can place. A sender maps its
own fields to column keys once and keeps sending them, while the sheet
moves on: a column is deleted (its key gone), or its key is claimed by a
column a workflow fills. Such a cell is skipped and named back to the
sender, and the rest of the row lands, so one stale key never costs a
push its other cells. A value that does not fit a column that IS there
is a different mistake, and the push refuses it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from openbower_schema.sheets import WorkflowColumn

if TYPE_CHECKING:
    from openbower_schema.sheets import SheetColumn

    from .models import Sheet


def pushable_columns(target: Sheet) -> list[SheetColumn]:
    """The columns a sender may fill, in display order: every column no
    workflow fills. A workflow column's value is written with the record
    of what filled it, and a delivery writes rows alone. The push schema
    lists exactly these, so what a sender reads and what lands agree."""
    return [column for column in target.columns if not isinstance(column, WorkflowColumn)]


def pushable_types(target: Sheet) -> dict[str, str]:
    """Key to type for every pushable column."""
    return {column.key: column.type for column in pushable_columns(target)}


def split_placeable(pushable: Mapping[str, str], cells: Mapping[str, str]) -> tuple[dict[str, str], list[str]]:
    """(cells to place, keys skipped): a cell lands only under a pushable
    column's key."""
    placed = {key: value for key, value in cells.items() if key in pushable}
    skipped = [key for key in cells if key not in pushable]
    return placed, skipped
