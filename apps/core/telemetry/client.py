"""The one door events leave by. `capture` never raises: telemetry is
best-effort, and a failure here must never touch the install, the tick
or the request it hangs off."""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from django.conf import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_built = False
_client: Any = None


def do_not_track() -> bool:
    """The consoledonottrack.com convention: any set value but 0/false."""
    return os.environ.get("DO_NOT_TRACK", "").strip().lower() not in ("", "0", "false")


def configured() -> bool:
    """Whether this process may send at all, before any per-install
    decision: a key, and no DO_NOT_TRACK."""
    return bool(settings.POSTHOG_API_KEY) and not do_not_track()


def _get() -> Any:
    """The PostHog client, built once per process (None when it cannot be)."""
    global _built, _client
    if _built:
        return _client
    with _lock:
        if _built:
            return _client
        try:
            from posthog import Posthog

            # No IP geolocation: a derived location would undercut the
            # anonymous promise.
            _client = Posthog(project_api_key=settings.POSTHOG_API_KEY, host=settings.POSTHOG_HOST, disable_geoip=True)
        except Exception:
            logger.exception("telemetry client init failed")
            _client = None
        _built = True
    return _client


def send(event: str, *, distinct_id: str, properties: dict[str, Any]) -> None:
    """Send one event as given, or nothing. Never raises. The gates
    (configured, the install's mode) are the caller's, `TelemetryService`."""
    try:
        client = _get()
        if client is None:
            return
        client.capture(event, distinct_id=distinct_id, properties=properties)
    except Exception:
        logger.exception("telemetry send failed for %s", event)


def flush() -> None:
    """Send what is batched. A short-lived command calls it before it
    exits, or its events die with the process."""
    try:
        client = _get()
        if client is not None:
            client.flush()
    except Exception:
        logger.exception("telemetry flush failed")
