import secrets
import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _

from openbower_kernel.models import BaseModel

from .constants import MODE_MAX_LENGTH, SECRET_BYTES, TelemetryMode


def _new_instance_id() -> str:
    return str(uuid.uuid4())


def _new_secret() -> str:
    return secrets.token_hex(SECRET_BYTES)


class TelemetrySettings(BaseModel):
    """The install's one telemetry row: its decision and its anonymous
    identity. At most one row, by the unique `singleton` flag.

    `instance_id` is a random UUID, the install's id on every event.
    `secret` keys the hash that stands in for a user's id (see
    `TelemetryService.anonymous_user_id`); it never leaves the install,
    so neither we nor the analytics vendor can turn an id back into a
    user, though we run the identity service that issued it."""

    singleton = models.BooleanField(default=True, unique=True, editable=False)
    mode = models.CharField(
        _("mode"), max_length=MODE_MAX_LENGTH, default=TelemetryMode.ON.value, help_text=_("TelemetryMode")
    )
    instance_id = models.CharField(_("instance id"), max_length=36, default=_new_instance_id, editable=False)
    secret = models.CharField(_("secret"), max_length=SECRET_BYTES * 2, default=_new_secret, editable=False)
    # The last UTC day a heartbeat reported: the day is the one fact both
    # the claim and the counts read, so heartbeats never overlap.
    last_reported_day = models.DateField(_("last reported day"), null=True, blank=True, editable=False)
    # When install_completed went: once per install, however often
    # `bower-admin install` is re-run.
    install_reported_at = models.DateTimeField(_("install reported at"), null=True, blank=True, editable=False)

    class Meta:
        verbose_name = _("telemetry settings")
        verbose_name_plural = _("telemetry settings")

    def __str__(self) -> str:
        return f"telemetry ({self.mode})"

    @property
    def is_off(self) -> bool:
        return self.mode == TelemetryMode.OFF.value
