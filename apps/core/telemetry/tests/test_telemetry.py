"""The telemetry promise: a self-hosted install sends anonymously unless
turned off, as itself (never a person), at most one heartbeat a day,
counts only; the hosted deployment sends nothing from the server; and
the browser is told what to send by its server alone.

Run: DJANGO_ENV=test uv run python manage.py test telemetry
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from common.testing import TEST_IDENTITY, login_session
from telemetry.constants import TelemetryEvent
from telemetry.heartbeat import HeartbeatProps
from telemetry.service import TelemetryService

KEY = "phc_test"
SEND = "telemetry.service.client.send"

Global = TelemetryService.Global


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class SendingGateTests(TestCase):
    def test_a_fresh_install_sends(self):
        # FAILS if telemetry turned opt-in: the never-asked default sends.
        self.assertIsNotNone(Global.sending())

    def test_nothing_sends_once_turned_off(self):
        Global.set_enabled(enabled=False)
        self.assertIsNone(Global.sending())

    def test_do_not_track_silences_the_install(self):
        with patch.dict("os.environ", {"DO_NOT_TRACK": "1"}):
            self.assertIsNone(Global.sending())

    @override_settings(POSTHOG_API_KEY="")
    def test_an_empty_key_silences_the_install(self):
        self.assertIsNone(Global.sending())

    @override_settings(SELF_HOSTED=False)
    def test_the_hosted_deployment_sends_nothing_from_the_server(self):
        # FAILS if the hosted API reports itself as an install.
        self.assertIsNone(Global.sending())


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class CaptureTests(TestCase):
    def test_an_event_is_the_install_and_never_a_person(self):
        with patch(SEND) as send:
            Global.capture(TelemetryEvent.INSTALL_COMPLETED)
        row = Global.current()
        send.assert_called_once()
        event = send.call_args.args[0]
        kwargs = send.call_args.kwargs
        self.assertEqual(event, "install_completed")
        self.assertEqual(kwargs["distinct_id"], row.instance_id)
        props = kwargs["properties"]
        self.assertEqual(props["deployment"], "self_hosted")
        self.assertEqual(props["instance_id"], row.instance_id)
        self.assertIs(props["$process_person_profile"], False)

    def test_turned_off_the_install_sends_nothing(self):
        Global.set_enabled(enabled=False)
        with patch(SEND) as send:
            call_command("emit_install_completed")
        send.assert_not_called()

    def test_a_send_failure_never_reaches_the_caller(self):
        with patch(SEND, side_effect=RuntimeError("down")), self.assertLogs("telemetry.service", "ERROR"):
            Global.capture(TelemetryEvent.INSTALL_COMPLETED)

    def test_turning_it_back_on_says_so_once(self):
        Global.set_enabled(enabled=False)
        with patch(SEND) as send:
            Global.set_enabled(enabled=True)
            Global.set_enabled(enabled=True)
        self.assertEqual([c.args[0] for c in send.call_args_list], ["telemetry_enabled"])


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class HeartbeatTests(TestCase):
    def test_one_heartbeat_a_day_however_often_the_tick_runs(self):
        # FAILS if the slot claim stops guarding: an hourly tick would
        # send 24 a day.
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
            call_command("emit_telemetry_heartbeat")
        self.assertEqual(send.call_count, 1)

    def test_the_next_day_sends_again(self):
        Global.current()
        now = timezone.now()
        self.assertTrue(Global.claim_heartbeat(now=now))
        self.assertFalse(Global.claim_heartbeat(now=now + timedelta(hours=1)))
        self.assertTrue(Global.claim_heartbeat(now=now + timedelta(days=1)))

    def test_the_heartbeat_carries_counts_and_kinds_only(self):
        # FAILS if a property appears that TELEMETRY.md does not list, or
        # a free-form string rides along.
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
        props = send.call_args.kwargs["properties"]
        stamped = {"version", "deployment", "instance_id", "$process_person_profile"}
        self.assertEqual(set(props) - stamped, set(HeartbeatProps.__annotations__))
        strings = {k for k, v in props.items() if isinstance(v, str)} - stamped
        self.assertEqual(strings, {"os", "arch"})

    def test_turned_off_there_is_no_heartbeat(self):
        Global.set_enabled(enabled=False)
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
        send.assert_not_called()


@override_settings(POSTHOG_API_KEY=KEY)
class AnalyticsConfigTests(TestCase):
    def setUp(self):
        login_session(self.client)

    def read(self) -> dict:
        resp = self.client.get(reverse("telemetry_config"))
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    @override_settings(SELF_HOSTED=False)
    def test_hosted_names_the_person(self):
        body = self.read()
        self.assertTrue(body["enabled"])
        self.assertEqual(body["deployment"], "hosted")
        self.assertEqual(body["distinct_id"], TEST_IDENTITY["id"])
        self.assertEqual(body["email"], TEST_IDENTITY["email"])
        self.assertIsNone(body["instance_id"])

    @override_settings(SELF_HOSTED=True)
    def test_self_hosted_names_no_one(self):
        # FAILS if a self-hosted browser is told the user's id or email.
        body = self.read()
        self.assertTrue(body["enabled"])
        self.assertEqual(body["deployment"], "self_hosted")
        self.assertNotIn(TEST_IDENTITY["id"], body["distinct_id"])
        self.assertIsNone(body["email"])
        self.assertEqual(body["instance_id"], Global.current().instance_id)
        # The server's own events for this user would use the same id.
        self.assertEqual(body["distinct_id"], Global.anonymous_user_id(Global.current(), TEST_IDENTITY["id"]))

    @override_settings(SELF_HOSTED=True)
    def test_self_hosted_turned_off_tells_the_browser_to_send_nothing(self):
        Global.set_enabled(enabled=False)
        body = self.read()
        self.assertFalse(body["enabled"])
        self.assertEqual(body["key"], "")
        self.assertEqual(body["distinct_id"], "")

    def test_signed_out_reads_nothing(self):
        self.client.cookies.clear()
        resp = self.client.get(reverse("telemetry_config"))
        self.assertIn(resp.status_code, (401, 403))


class AnonymousIdTests(TestCase):
    def test_the_stand_in_is_stable_here_and_differs_elsewhere(self):
        row = Global.current()
        first = Global.anonymous_user_id(row, "01USER")
        self.assertEqual(first, Global.anonymous_user_id(row, "01USER"))
        self.assertNotEqual(first, Global.anonymous_user_id(row, "01OTHER"))
        row.secret = "ab" * 32
        self.assertNotEqual(first, Global.anonymous_user_id(row, "01USER"))
