"""One cron tick: send the install's daily heartbeat if today's has not
gone. The schedule is apps/core/crontab's (hourly); the slot claim makes
it at most one a day however often it runs, and nothing at all when the
install does not send."""

from __future__ import annotations

import logging

from django.core.management.base import BaseCommand
from django.utils import timezone

from ... import client
from ...constants import TelemetryEvent
from ...heartbeat import gather
from ...service import TelemetryService

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send the anonymous daily heartbeat, at most once a day (nothing when telemetry is off)."

    def handle(self, *args, **options) -> None:
        if TelemetryService.Global.sending() is None:
            return
        now = timezone.now()
        if not TelemetryService.Global.claim_heartbeat(now=now):
            return
        # The slot is already taken, so a failure here misses today
        # rather than sending twice; a tick never fails on telemetry.
        try:
            props = gather(now)
        except Exception:
            logger.exception("heartbeat gather failed")
            return
        TelemetryService.Global.capture(TelemetryEvent.INSTANCE_HEARTBEAT, dict(props))
        client.flush()
