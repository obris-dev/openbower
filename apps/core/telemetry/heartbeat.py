"""The daily heartbeat's properties: what the install is and how much it
was used, in counts and kinds only. The keys are the contract with the
dashboards and TELEMETRY.md, which lists them; HeartbeatProps pins them
so the event can never quietly grow a free-form field."""

from __future__ import annotations

import platform
from datetime import datetime
from typing import TypedDict

from agents.services import AgentService
from sheets.services.usage import SheetUsageService
from webhooks.services import WebhookDeliveryService

from .constants import HEARTBEAT_WINDOW


class HeartbeatProps(TypedDict):
    os: str
    arch: str
    accounts: int
    sheets: int
    rows: int
    columns_by_kind: dict[str, int]
    agents_by_custody: dict[str, int]
    agents_by_provider: dict[str, int]
    rows_added_24h: int
    cells_by_state_24h: dict[str, int]
    runs_by_status_24h: dict[str, int]
    webhooks_by_status_24h: dict[str, int]


def gather(now: datetime) -> HeartbeatProps:
    since = now - HEARTBEAT_WINDOW
    usage = SheetUsageService.Global
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "accounts": usage.accounts(),
        "sheets": usage.sheets(),
        "rows": usage.rows(),
        "columns_by_kind": usage.columns_by_kind(),
        "agents_by_custody": AgentService.Global.count_by_custody(),
        "agents_by_provider": AgentService.Global.count_by_provider(),
        "rows_added_24h": usage.rows_added_since(since),
        "cells_by_state_24h": usage.cells_by_state_since(since),
        "runs_by_status_24h": usage.runs_by_status_since(since),
        "webhooks_by_status_24h": WebhookDeliveryService.Global.count_by_status_since(since),
    }
