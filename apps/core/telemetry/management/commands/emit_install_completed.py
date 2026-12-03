"""Run by `bower-admin install` once the stack is up: tells us an install
finished, once per install (a re-run of the installer reports nothing).
Best-effort (the installer ignores its exit), and nothing at all when
telemetry is off."""

from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from ...constants import TelemetryEvent
from ...service import TelemetryService


class Command(BaseCommand):
    help = "Send install_completed (nothing when telemetry is off)."

    def handle(self, *args, **options) -> None:
        if TelemetryService.Global.install_sending() is None:
            return
        if not TelemetryService.Global.claim_install_report(now=timezone.now()):
            return
        TelemetryService.Global.capture_install(TelemetryEvent.INSTALL_COMPLETED)
