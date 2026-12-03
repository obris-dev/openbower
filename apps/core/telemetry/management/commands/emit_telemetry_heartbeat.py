"""One cron tick: send the install's daily heartbeat if today's has not
gone. The schedule is apps/core/crontab's (hourly); the operation keeps
it to one a day and sends nothing when the install does not send."""

from __future__ import annotations

import logging

from django.core.management.base import BaseCommand

from ...operations.send_heartbeat import SendHeartbeatOperation

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = "Send the pseudonymous daily heartbeat, at most once a day (the compose cron's tick)."

    def handle(self, *args, **options) -> None:
        sent = SendHeartbeatOperation().run()
        logger.info("emit_telemetry_heartbeat: sent=%s", sent)
