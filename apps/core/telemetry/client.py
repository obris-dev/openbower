"""Where events leave for PostHog, by two clients matched to who waits.

The install's own events are sent from one-off commands (the installer,
the cron tick, `telemetry enable`), which wait on the send: they go
INLINE, one short request and no retry, so a slow or blocked PostHog
costs a command seconds and drops the event. A person's actions are sent
from the API and the workers, which must never wait: they go to a
BACKGROUND queue the library drains on its own thread, with its retries.

`send` never raises: telemetry is best-effort, and a failure here must
never touch the install, the tick or the request it hangs off."""

from __future__ import annotations

import logging
import threading
from datetime import datetime
from typing import Any

from django.conf import settings
from posthog import Posthog

from .constants import INLINE_SEND_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_clients: dict[bool, Posthog | None] = {}


def configured() -> bool:
    """Whether this process may send at all, before any per-install
    decision: a key, and no DO_NOT_TRACK."""
    return bool(settings.POSTHOG_API_KEY) and not settings.DO_NOT_TRACK


def _build(*, inline: bool) -> Posthog:
    # Located by the server's IP: roughly where it runs (the library's
    # default is off, so it is named).
    shared: dict[str, Any] = {
        "project_api_key": settings.POSTHOG_API_KEY,
        "host": settings.POSTHOG_HOST,
        "disable_geoip": False,
    }
    if inline:
        return Posthog(**shared, sync_mode=True, timeout=INLINE_SEND_TIMEOUT_SECONDS, max_retries=0)
    return Posthog(**shared)


def _get(*, inline: bool) -> Posthog | None:
    """The client of that kind, built once per process (None when it
    cannot be). A process only ever builds the kind it sends with."""
    if inline in _clients:
        return _clients[inline]
    with _lock:
        if inline not in _clients:
            try:
                _clients[inline] = _build(inline=inline)
            except Exception:
                logger.exception("telemetry client init failed")
                _clients[inline] = None
    return _clients[inline]


def send(
    event: str,
    *,
    distinct_id: str,
    properties: dict[str, Any],
    inline: bool,
    timestamp: datetime | None = None,
) -> None:
    """Send one event as given, or nothing. Never raises. Inline returns
    once the one request is done or has failed; background returns at
    once. The gates (configured, the install's mode) are the caller's,
    `TelemetryService`."""
    try:
        client = _get(inline=inline)
        if client is None:
            return
        client.capture(event, distinct_id=distinct_id, properties=properties, timestamp=timestamp)
    except Exception:
        logger.exception("telemetry send failed for %s", event)
