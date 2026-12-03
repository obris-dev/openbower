"""What this server sends to usage analytics, and as whom.

Two kinds of sender. The INSTALL (a self-hosted one only) sends its own
events: install finished, the daily heartbeat. A PERSON's actions (a
sheet created, a column added...) are sent from here after the write
commits, on hosted and self-hosted alike: hosted names the person (their
id, their email on the person); self-hosted sends a stand-in for them
that only this install can make, with the install's id.

Hosted vs self-hosted is the settings profile's `SELF_HOSTED`, never a
variable of its own. Nothing is sent without a key or with DO_NOT_TRACK;
a self-hosted install also sends nothing once turned off."""

from __future__ import annotations

import hashlib
import hmac
import logging
from datetime import date, datetime
from typing import Any, Protocol

from django.conf import settings
from django.db import transaction
from django.db.models import Q

from . import client
from .constants import TelemetryDeployment, TelemetryEvent, TelemetryMode, TelemetryVia
from .events import declared_keys
from .models import TelemetrySettings

logger = logging.getLogger(__name__)

# The anonymous user id's length in hex: 128 bits, ample to never collide
# within an install.
_ANONYMOUS_ID_HEX = 32


class Person(Protocol):
    """Who acted: the request principal (`auth_client.AppUser`)."""

    id: str
    email: str


def deployment() -> TelemetryDeployment:
    return TelemetryDeployment.SELF_HOSTED if settings.SELF_HOSTED else TelemetryDeployment.HOSTED


class TelemetryGlobal:
    """Install-wide: one settings row, no account."""

    @staticmethod
    def current() -> TelemetrySettings:
        """The row, created on first read (its ids mint with it)."""
        row, _ = TelemetrySettings.objects.get_or_create(singleton=True)
        return row

    @staticmethod
    def reporting() -> TelemetrySettings | None:
        """The deployment's row when it sends its own daily report: a key,
        no DO_NOT_TRACK, and on a self-hosted install not turned off. The
        hosted deployment reports too (its row names it across days, read
        once a day by the cron, never per action). None otherwise."""
        if not client.configured():
            return None
        row = TelemetryGlobal.current()
        if settings.SELF_HOSTED and row.is_off:
            return None
        return row

    @staticmethod
    def install_sending() -> TelemetrySettings | None:
        """The row when this INSTALL sends its install events: self-hosted
        only (the hosted deployment is not installed)."""
        if not settings.SELF_HOSTED:
            return None
        return TelemetryGlobal.reporting()

    @staticmethod
    def _declared(event: TelemetryEvent, properties: dict[str, Any] | None) -> dict[str, Any]:
        """Only the keys the event declares (events.py): an undeclared
        one is dropped and logged, never sent."""
        allowed = declared_keys(event)
        given = properties or {}
        stray = sorted(set(given) - allowed)
        if stray:
            logger.error("telemetry %s dropped undeclared properties %s", event, stray)
        return {key: value for key, value in given.items() if key in allowed}

    @staticmethod
    def _stamp(properties: dict[str, Any] | None) -> dict[str, Any]:
        return {**(properties or {}), "version": settings.PRODUCT_VERSION, "deployment": deployment().value}

    @staticmethod
    def capture_install(event: TelemetryEvent, properties: dict[str, Any] | None = None) -> None:
        """One install event (install finished, telemetry back on), or
        nothing: self-hosted only. Never raises."""
        try:
            row = TelemetryGlobal.install_sending()
            if row is not None:
                TelemetryGlobal.capture_as(row, event, properties)
        except Exception:
            logger.exception("telemetry capture failed for %s", event)

    @staticmethod
    def capture_as(
        row: TelemetrySettings,
        event: TelemetryEvent,
        properties: dict[str, Any] | None = None,
        *,
        timestamp: datetime | None = None,
    ) -> None:
        """One event from the deployment itself, sent as its row's id with
        no person profile (a deployment never becomes a person), inline:
        only one-off commands send these. The caller gated the row. Never
        raises."""
        try:
            stamped = TelemetryGlobal._stamp(properties)
            stamped["instance_id"] = row.instance_id
            stamped["$process_person_profile"] = False
            client.send(event.value, distinct_id=row.instance_id, properties=stamped, inline=True, timestamp=timestamp)
        except Exception:
            logger.exception("telemetry capture failed for %s", event)

    @staticmethod
    def track(
        *, person: Person, event: TelemetryEvent, via: TelemetryVia, properties: dict[str, Any] | None = None
    ) -> None:
        """One person's action, sent once the surrounding write commits
        (a rolled-back write never counts). Never raises."""
        transaction.on_commit(lambda: TelemetryGlobal._send_action(person, event, via, properties))

    @staticmethod
    def _send_action(
        person: Person, event: TelemetryEvent, via: TelemetryVia, properties: dict[str, Any] | None
    ) -> None:
        try:
            stamped = TelemetryGlobal._stamp(TelemetryGlobal._declared(event, properties))
            stamped["via"] = via.value
            if settings.SELF_HOSTED:
                row = TelemetryGlobal.install_sending()
                if row is None:
                    return
                distinct_id = TelemetryGlobal.anonymous_user_id(row, person.id)
                stamped["instance_id"] = row.instance_id
                stamped["$process_person_profile"] = False
            else:
                # Hosted needs only a key: no row, no query.
                if not client.configured():
                    return
                distinct_id = person.id
                # A machine key's identity can carry no email; an empty
                # one would overwrite the person's.
                if person.email:
                    stamped["$set"] = {"email": person.email}
            client.send(event.value, distinct_id=distinct_id, properties=stamped, inline=False)
        except Exception:
            logger.exception("telemetry track failed for %s", event)

    @staticmethod
    def set_enabled(*, enabled: bool) -> TelemetrySettings:
        """Turn the install's telemetry on or off. Turning it
        back on after an off sends `telemetry_enabled`, once."""
        row = TelemetryGlobal.current()
        was_off = row.is_off
        row.mode = TelemetryMode.ON.value if enabled else TelemetryMode.OFF.value
        row.save(update_fields=["mode", "updated_at"])
        if enabled and was_off:
            TelemetryGlobal.capture_install(TelemetryEvent.TELEMETRY_ENABLED)
        return row

    @staticmethod
    def claim_install_report(*, now: datetime) -> bool:
        """Take the one install_completed report: one conditional UPDATE,
        so a re-run of the installer never reports again. True when this
        call won. The row must exist (`install_sending` creates it)."""
        claimed = (
            TelemetrySettings.objects.filter(singleton=True, install_reported_at__isnull=True)
            .exclude(mode=TelemetryMode.OFF.value)
            .update(install_reported_at=now)
        )
        return claimed == 1

    @staticmethod
    def claim_heartbeat(*, day: date) -> bool:
        """Take the heartbeat for one UTC day: one conditional UPDATE, so of
        all the ticks that day exactly one wins, however many run. True
        when this call won. The row must exist (`install_sending` creates
        it)."""
        claimed = (
            TelemetrySettings.objects.filter(singleton=True)
            .exclude(mode=TelemetryMode.OFF.value)
            .filter(Q(last_reported_day__isnull=True) | Q(last_reported_day__lt=day))
            .update(last_reported_day=day)
        )
        return claimed == 1

    @staticmethod
    def anonymous_user_id(row: TelemetrySettings, user_id: str) -> str:
        """A person's stand-in on this install: keyed by the install's
        secret, so it is stable here and meaningless anywhere else, even
        to the identity service that issued the id."""
        digest = hmac.new(bytes.fromhex(row.secret), user_id.encode(), hashlib.sha256)
        return digest.hexdigest()[:_ANONYMOUS_ID_HEX]


class TelemetryService:
    Global = TelemetryGlobal
