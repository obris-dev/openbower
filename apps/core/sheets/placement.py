"""Where an arriving row's cells land on a sheet. A key falls in one of
three places: a column a sender may fill, a column a workflow fills, or
no column at all.

No column: a sender maps its own fields to column keys once and keeps
sending them, while the sheet moves on (a column is deleted). Such a cell
is skipped and the rest of the row lands, so one stale key never costs a
row its other cells.

A workflow column: its value is written with the record of what filled
it, and an append writes rows alone, so a value sent for one is a misuse
of the contract, refused wherever the caller can still be answered."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING

from openbower_schema.sheets import WorkflowColumn

if TYPE_CHECKING:
    from openbower_schema.sheets import SheetColumn

    from .models import Sheet


def pushable_columns(target: Sheet) -> list[SheetColumn]:
    """The columns a sender may fill, in display order: every column no
    workflow fills. The push schema lists exactly these."""
    return [column for column in target.columns if not isinstance(column, WorkflowColumn)]


@dataclass(frozen=True)
class PlacedCells:
    """One row's cells sorted by where their keys fall."""

    # Under a column a sender may fill.
    cells: dict[str, str]
    # Keys no column holds.
    missing: list[str]
    # Keys a workflow column holds.
    workflow: list[str]


@dataclass(frozen=True)
class ColumnPlacement:
    """A sheet's columns as placement reads them, built once per batch."""

    # Key to type for every pushable column.
    pushable: dict[str, str]
    workflow: frozenset[str]

    @classmethod
    def of(cls, target: Sheet) -> ColumnPlacement:
        return cls(
            pushable={column.key: column.type for column in pushable_columns(target)},
            workflow=frozenset(column.key for column in target.columns if isinstance(column, WorkflowColumn)),
        )

    def place(self, cells: Mapping[str, str]) -> PlacedCells:
        return PlacedCells(
            cells={key: value for key, value in cells.items() if key in self.pushable},
            missing=[key for key in cells if key not in self.pushable and key not in self.workflow],
            workflow=[key for key in cells if key in self.workflow],
        )
