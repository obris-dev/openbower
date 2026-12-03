"""Where a view reports a person's action: who acted and how the
request was authenticated are read off the request, so a view names
only what happened, with its event's typed properties (events.py)."""

from __future__ import annotations

from rest_framework.request import Request

from resource_server import MachineTokenAuthentication

from .constants import TelemetryEvent, TelemetryVia
from .events import ActionProperties
from .service import TelemetryService


def via(request: Request) -> TelemetryVia:
    """API when a machine key carried the request, the app otherwise."""
    if isinstance(request.successful_authenticator, MachineTokenAuthentication):
        return TelemetryVia.API
    return TelemetryVia.APP


def track_action(request: Request, event: TelemetryEvent, properties: ActionProperties) -> None:
    """Send one action after the write commits. Call it on the success
    path only, with the event's own typed properties."""
    TelemetryService.Global.track(person=request.user, event=event, via=via(request), properties=dict(properties))
