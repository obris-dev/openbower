"""The install's telemetry: whether it sends, as whom, and the two
writes its commands make (the mode, the heartbeat's slot).

Hosted vs self-hosted is the settings profile's `SELF_HOSTED`, never a
variable of its own: our hosted API runs `cloud`, everything else is
self-hosted. A self-hosted install sends anonymously unless turned off;
the hosted one sends nothing from here (its analytics is the web's,
identified, see `analytics_config`)."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import datetime
from typing import Any

from django.conf import settings
from django.db.models import Q

from openbower_schema import AnalyticsConfig, TelemetryDeployment

from . import client
from .constants import HEARTBEAT_MIN_INTERVAL, TelemetryEvent, TelemetryMode
from .models import TelemetrySettings

logger = logging.getLogger(__name__)

# The anonymous user id's length in hex: 128 bits, ample to never collide
# within an install.
_ANONYMOUS_ID_HEX = 32


def deployment() -> TelemetryDeployment:
    return TelemetryDeployment.SELF_HOSTED if settings.SELF_HOSTED else TelemetryDeployment.HOSTED


def _product_version() -> str:
    return settings.PRODUCT_VERSION


class TelemetryGlobal:
    """Install-wide: one settings row, no account."""

    @staticmethod
    def current() -> TelemetrySettings:
        """The row, created on first read (its ids mint with it)."""
        row, _ = TelemetrySettings.objects.get_or_create(singleton=True)
        return row

    @staticmethod
    def sending() -> TelemetrySettings | None:
        """The row when this install sends: self-hosted, a key, no
        DO_NOT_TRACK, and not turned off. None otherwise."""
        if not settings.SELF_HOSTED or not client.configured():
            return None
        row = TelemetryGlobal.current()
        if row.is_off:
            return None
        return row

    @staticmethod
    def capture(event: TelemetryEvent, properties: dict[str, Any] | None = None) -> None:
        """One install-level event, or nothing. Never raises. Sent as the
        install, with no person profile: installs never become people."""
        try:
            row = TelemetryGlobal.sending()
            if row is None:
                return
            stamped = {
                **(properties or {}),
                "version": _product_version(),
                "deployment": TelemetryDeployment.SELF_HOSTED.value,
                "instance_id": row.instance_id,
                "$process_person_profile": False,
            }
            client.send(event.value, distinct_id=row.instance_id, properties=stamped)
        except Exception:
            logger.exception("telemetry capture failed for %s", event)

    @staticmethod
    def set_enabled(*, enabled: bool) -> TelemetrySettings:
        """Turn the install's telemetry on (anonymous) or off. Turning it
        back on after an off sends `telemetry_enabled`, once."""
        row = TelemetryGlobal.current()
        was_off = row.is_off
        row.mode = TelemetryMode.ANONYMOUS.value if enabled else TelemetryMode.OFF.value
        row.save(update_fields=["mode", "updated_at"])
        if enabled and was_off:
            TelemetryGlobal.capture(TelemetryEvent.TELEMETRY_ENABLED)
        return row

    @staticmethod
    def claim_heartbeat(*, now: datetime) -> bool:
        """Take today's heartbeat slot: one conditional UPDATE, so two
        overlapping ticks can never both send. True when this call won.
        The row must exist (`sending` creates it)."""
        claimed = (
            TelemetrySettings.objects.filter(singleton=True)
            .exclude(mode=TelemetryMode.OFF.value)
            .filter(Q(last_heartbeat_at__isnull=True) | Q(last_heartbeat_at__lt=now - HEARTBEAT_MIN_INTERVAL))
            .update(last_heartbeat_at=now)
        )
        return claimed == 1

    @staticmethod
    def anonymous_user_id(row: TelemetrySettings, user_id: str) -> str:
        """A user's stand-in on this install: keyed by the install's
        secret, so it is stable here and meaningless anywhere else."""
        digest = hmac.new(bytes.fromhex(row.secret), user_id.encode(), hashlib.sha256)
        return digest.hexdigest()[:_ANONYMOUS_ID_HEX]

    @staticmethod
    def analytics_config(*, user_id: str, email: str) -> AnalyticsConfig:
        """What the signed-in browser sends, decided here so the web
        carries no key or identity of its own. Hosted: the user, by id
        and email. Self-hosted: the user's anonymous stand-in and the
        install's id, or nothing when the install does not send."""
        where = deployment()
        if where == TelemetryDeployment.HOSTED:
            if not client.configured():
                return AnalyticsConfig(enabled=False, deployment=where)
            return AnalyticsConfig(
                enabled=True,
                key=settings.POSTHOG_API_KEY,
                host=settings.POSTHOG_HOST,
                deployment=where,
                distinct_id=user_id,
                email=email,
            )
        row = TelemetryGlobal.sending()
        if row is None:
            return AnalyticsConfig(enabled=False, deployment=where)
        return AnalyticsConfig(
            enabled=True,
            key=settings.POSTHOG_API_KEY,
            host=settings.POSTHOG_HOST,
            deployment=where,
            distinct_id=TelemetryGlobal.anonymous_user_id(row, user_id),
            instance_id=row.instance_id,
        )


class TelemetryService:
    Global = TelemetryGlobal
