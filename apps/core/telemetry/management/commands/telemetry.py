"""`manage.py telemetry status|enable|disable` (bower-admin telemetry):
read or set this install's pseudonymous telemetry."""

from __future__ import annotations

from django.conf import settings
from django.core.management.base import BaseCommand

from ...service import TelemetryService

_STATUS = "status"
_ENABLE = "enable"
_DISABLE = "disable"


class Command(BaseCommand):
    help = "Show, enable or disable this install's pseudonymous usage telemetry."

    def add_arguments(self, parser) -> None:
        parser.add_argument("action", nargs="?", default=_STATUS, choices=[_STATUS, _ENABLE, _DISABLE])

    def handle(self, *args, **options) -> None:
        action = options["action"]
        if action == _ENABLE:
            TelemetryService.Global.set_enabled(enabled=True)
        elif action == _DISABLE:
            TelemetryService.Global.set_enabled(enabled=False)
        self.stdout.write(self._status())

    @staticmethod
    def _status() -> str:
        if settings.DO_NOT_TRACK:
            return "Telemetry: off (DO_NOT_TRACK is set)."
        if not settings.POSTHOG_API_KEY:
            return "Telemetry: off (POSTHOG_API_KEY is empty)."
        if not settings.SELF_HOSTED:
            return "Telemetry: hosted deployment; people's actions are sent identified, no install events."
        if TelemetryService.Global.current().is_off:
            return "Telemetry: off. Turn it on with: bower-admin telemetry enable"
        return "Telemetry: on, pseudonymous. What it sends: apps/core/TELEMETRY.md. Turn it off with: bower-admin telemetry disable"
