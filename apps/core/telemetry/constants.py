from datetime import timedelta
from enum import StrEnum


class TelemetryMode(StrEnum):
    """An install's telemetry decision. Opt-out: UNSET (never asked) sends,
    like ANONYMOUS; only OFF is silent. A bare CharField over this enum,
    so a member added later is never a migration."""

    UNSET = "unset"
    ANONYMOUS = "anonymous"
    OFF = "off"


# The events this install sends. Their properties are counts, kinds and
# the version: never a value, a prompt, a name, a URL or an email.
class TelemetryEvent(StrEnum):
    INSTALL_COMPLETED = "install_completed"
    INSTANCE_HEARTBEAT = "instance_heartbeat"
    TELEMETRY_ENABLED = "telemetry_enabled"


MODE_MAX_LENGTH = 16
SECRET_BYTES = 32

# The heartbeat rides an hourly cron tick and claims its slot when the
# last one is at least this old: under a day, so a tick landing a few
# minutes early never skips a day.
HEARTBEAT_MIN_INTERVAL = timedelta(hours=20)
# What the heartbeat's activity counts look back over.
HEARTBEAT_WINDOW = timedelta(hours=24)
