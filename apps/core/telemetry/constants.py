from enum import StrEnum


class TelemetryMode(StrEnum):
    """An install's telemetry decision. Opt-out: a new install is ON; only
    OFF is silent. A bare CharField over this enum, so a member added
    later is never a migration."""

    ON = "on"
    OFF = "off"


# Every event the server sends. Their properties are counts, kinds,
# flags and the version: never a value, a prompt, a name, a URL or an
# email (a hosted person's email rides the person, not the event).
class TelemetryEvent(StrEnum):
    # The install's own: self-hosted only.
    INSTALL_COMPLETED = "install_completed"
    INSTANCE_HEARTBEAT = "instance_heartbeat"
    TELEMETRY_ENABLED = "telemetry_enabled"
    # A person's actions, after the write commits: hosted and self-hosted.
    SHEET_CREATED = "sheet_created"
    COLUMN_ADDED = "column_added"
    FILL_STARTED = "fill_started"
    AGENT_CREATED = "agent_created"
    SIGNAL_CREATED = "signal_created"


class TelemetryDeployment(StrEnum):
    """Which kind of install an event came from, on every event: our own
    hosted deployment (`SELF_HOSTED` False), or anyone else's."""

    HOSTED = "hosted"
    SELF_HOSTED = "self_hosted"


class TelemetryVia(StrEnum):
    """How an action's request was authenticated: the app (a session) or
    the API (a machine key)."""

    APP = "app"
    API = "api"


class ColumnAgent(StrEnum):
    """Whose agent an AI column runs, on column_added: its own prompt, or
    a saved agent from the roster."""

    OWN = "own"
    SAVED = "saved"


MODE_MAX_LENGTH = 16
# An install event is sent inline by a one-off command that waits on it:
# one request this long, no retry, then the event is dropped.
INLINE_SEND_TIMEOUT_SECONDS = 3
SECRET_BYTES = 32
