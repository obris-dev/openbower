"""The runnable: SendHeartbeatOperation().run() -> whether it sent.

The install's daily heartbeat, what the hourly cron tick runs: the
container's os and arch, and what arrived and ran on the last full UTC day, in counts
and kinds only. The day is the one fact the claim and the counts both
read: one heartbeat per day, each counting exactly that day's rows (an
id range between the day's two marks), so summing them never counts a
row twice. A day the install was not running is skipped, not
backfilled. The keys are the contract with the dashboards and
TELEMETRY.md, which lists them; HeartbeatProps pins them so the event
can never quietly grow a free-form field."""

from __future__ import annotations

import logging
import platform
from datetime import UTC, date, datetime, time, timedelta
from typing import TypedDict

from django.utils import timezone

from sheets.services.usage import SheetUsageService
from webhooks.services import WebhookDeliveryService

from ..constants import TelemetryEvent
from ..service import TelemetryService

logger = logging.getLogger(__name__)


class HeartbeatProps(TypedDict):
    day: str
    os: str
    arch: str
    rows_added: int
    cells_by_state: dict[str, int]
    runs_by_status: dict[str, int]
    webhooks_by_status: dict[str, int]


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


def _gather(day: date) -> HeartbeatProps:
    start = _start_of(day)
    end = _start_of(day + timedelta(days=1))
    usage = SheetUsageService.Global
    return {
        "day": day.isoformat(),
        "os": platform.system(),
        "arch": platform.machine(),
        "rows_added": usage.rows_added_between(start, end),
        "cells_by_state": usage.cells_by_state_between(start, end),
        "runs_by_status": usage.runs_by_status_between(start, end),
        "webhooks_by_status": WebhookDeliveryService.Global.count_by_status_between(start, end),
    }


class SendHeartbeatOperation:
    def run(self) -> bool:
        """Report yesterday (UTC) if this deployment sends (a self-hosted
        install, or the hosted deployment with its key) and no tick has
        reported it yet. The gather and the send never raise: a failure
        after the claim misses that day rather than reporting it twice. A
        database error in the claim raises, like any cron command's."""
        row = TelemetryService.Global.reporting()
        if row is None:
            return False
        day = timezone.now().astimezone(UTC).date() - timedelta(days=1)
        if not TelemetryService.Global.claim_heartbeat(day=day):
            return False
        try:
            props = _gather(day)
        except Exception:
            logger.exception("heartbeat gather failed")
            return False
        # Dated to the day it describes, so daily charts place it there
        # rather than on the morning it was sent.
        dated = _start_of(day) + timedelta(hours=12)
        TelemetryService.Global.capture_as(row, TelemetryEvent.INSTANCE_HEARTBEAT, dict(props), timestamp=dated)
        return True
