"""Every action event's properties, defined once: what each event may
carry, all kinds and flags, never content. A view builds its event with
the typed constructor here; the sender drops any key the event does not
declare, and TELEMETRY.md lists exactly these (a test holds the two
together)."""

from __future__ import annotations

from typing import NotRequired, TypedDict

from .constants import TelemetryEvent


class SheetCreated(TypedDict):
    origin: str  # SheetOrigin: manual | csv


class ColumnAdded(TypedDict):
    kind: str  # the contract's column kind: plain | ai | webhook
    type: NotRequired[str]  # a plain column's ColumnType
    agent: NotRequired[str]  # an AI column's ColumnAgent: own | saved
    provider: NotRequired[str]  # an AI column's agent's protocol


class FillStarted(TypedDict):
    scoped: bool  # a row count was named


class AgentCreated(TypedDict):
    provider: str  # the protocol its model speaks


class SignalCreated(TypedDict):
    type: str  # the signal type


type ActionProperties = SheetCreated | ColumnAdded | FillStarted | AgentCreated | SignalCreated

ACTION_PROPERTIES: dict[TelemetryEvent, type] = {
    TelemetryEvent.SHEET_CREATED: SheetCreated,
    TelemetryEvent.COLUMN_ADDED: ColumnAdded,
    TelemetryEvent.FILL_STARTED: FillStarted,
    TelemetryEvent.AGENT_CREATED: AgentCreated,
    TelemetryEvent.SIGNAL_CREATED: SignalCreated,
}


def declared_keys(event: TelemetryEvent) -> frozenset[str]:
    """The keys an action event may carry; none for an event the table
    does not hold."""
    shape = ACTION_PROPERTIES.get(event)
    return frozenset(shape.__annotations__) if shape else frozenset()
