"""Run by `bower-admin install` once the stack is up: tells us an install
finished. Best-effort (the installer ignores its exit), and nothing at
all when telemetry is off."""

from __future__ import annotations

from django.core.management.base import BaseCommand

from ... import client
from ...constants import TelemetryEvent
from ...service import TelemetryService


class Command(BaseCommand):
    help = "Send install_completed (nothing when telemetry is off)."

    def handle(self, *args, **options) -> None:
        TelemetryService.Global.capture(TelemetryEvent.INSTALL_COMPLETED)
        client.flush()
