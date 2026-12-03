"""Usage analytics, as the app's server hands it to the web client: the
server decides whether the browser sends anything, where, and as whom,
so a self-hosted app never carries a key or an identity of its own."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class TelemetryDeployment(StrEnum):
    """Which kind of install an event came from, on every event. Hosted
    is our own deployment; anything else is self-hosted."""

    HOSTED = "hosted"
    SELF_HOSTED = "self_hosted"


class AnalyticsConfig(BaseModel):
    """GET /v1/telemetry/config: whether the signed-in browser sends usage
    analytics, and as whom. Disabled, every other field is empty and the
    client loads nothing."""

    enabled: bool
    key: str = Field(default="", description="The PostHog project key (write-only, public).")
    host: str = Field(default="", description="Where events are sent.")
    deployment: TelemetryDeployment
    distinct_id: str = Field(
        default="",
        description="Who the events are from: the user's id on the hosted app; on a self-hosted "
        "install, a keyed hash of it that never leaves the install reversible.",
    )
    email: str | None = Field(default=None, description="The user's email, hosted only.")
    instance_id: str | None = Field(default=None, description="The install's anonymous id, self-hosted only.")
