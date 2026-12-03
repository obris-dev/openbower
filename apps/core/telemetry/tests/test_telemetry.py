"""The telemetry promise. A self-hosted install sends anonymously unless
turned off: its own events as itself (never a person), one heartbeat a
day of counts, and a person's actions as a stand-in only it can make.
The hosted deployment sends people's actions identified and no install
events. Nothing is sent without a key or with DO_NOT_TRACK.

Run: DJANGO_ENV=test uv run python manage.py test telemetry
"""

from __future__ import annotations

import io
import logging
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import caches
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from agents.services import AgentNotFound
from auth_client.authentication import AppSessionAuthentication
from common.testing import TEST_IDENTITY, FakeResponse, login_session
from openbower_kernel.fields import min_ulid_at
from openbower_schema import CUSTOM_SIGNAL_TYPE
from resource_server import MachineTokenAuthentication
from sheets.constants import SheetOrigin
from sheets.models import NodeRun, SheetCellState, SheetRow
from sheets.services.sheets import SheetService
from sheets.services.usage import SheetUsageService
from sheets.tests.fill_helpers import post_column_fill
from sheets.tests.test_column_agent import CONFIG, ColumnAgentTestCase
from signals.tests.fakes import FakeIdentity, FakeSignals, install
from telemetry import client
from telemetry.actions import via
from telemetry.constants import INLINE_SEND_TIMEOUT_SECONDS, TelemetryEvent, TelemetryVia
from telemetry.events import ACTION_PROPERTIES, declared_keys
from telemetry.log_filters import WithoutTraceback
from telemetry.models import TelemetrySettings
from telemetry.operations.send_heartbeat import HeartbeatProps, SendHeartbeatOperation
from telemetry.service import TelemetryService
from webhooks.models import WebhookDelivery
from webhooks.services import WebhookDeliveryService, WebhookDestinationService

KEY = "phc_test"
SEND = "telemetry.service.client.send"

Global = TelemetryService.Global


class _Person:
    id = TEST_IDENTITY["id"]
    email = TEST_IDENTITY["email"]


def _sent(send) -> list[tuple[str, str, dict]]:
    return [(c.args[0], c.kwargs["distinct_id"], c.kwargs["properties"]) for c in send.call_args_list]


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class GateTests(TestCase):
    def test_a_fresh_install_sends(self):
        # FAILS if telemetry turned opt-in: the never-asked default sends.
        self.assertIsNotNone(Global.install_sending())

    def test_nothing_sends_once_turned_off(self):
        Global.set_enabled(enabled=False)
        self.assertIsNone(Global.install_sending())

    @override_settings(DO_NOT_TRACK=True)
    def test_do_not_track_silences_the_server(self):
        self.assertIsNone(Global.install_sending())

    @override_settings(POSTHOG_API_KEY="")
    def test_an_empty_key_silences_the_server(self):
        self.assertIsNone(Global.install_sending())

    @override_settings(SELF_HOSTED=False)
    def test_the_hosted_deployment_is_not_an_install(self):
        # FAILS if the hosted API reports install events.
        self.assertIsNone(Global.install_sending())


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class InstallEventTests(TestCase):
    def test_an_install_event_is_the_install_and_never_a_person(self):
        with patch(SEND) as send:
            call_command("emit_install_completed")
        [(event, distinct_id, props)] = _sent(send)
        row = Global.current()
        self.assertEqual(event, "install_completed")
        self.assertEqual(distinct_id, row.instance_id)
        self.assertEqual(props["deployment"], "self_hosted")
        self.assertEqual(props["instance_id"], row.instance_id)
        self.assertIs(props["$process_person_profile"], False)

    def test_a_reinstall_never_reports_again(self):
        # FAILS if re-running the installer counts as another install.
        with patch(SEND) as send:
            call_command("emit_install_completed")
            call_command("emit_install_completed")
        self.assertEqual([event for event, _, _ in _sent(send)], ["install_completed"])

    def test_turned_off_the_install_sends_nothing(self):
        Global.set_enabled(enabled=False)
        with patch(SEND) as send:
            call_command("emit_install_completed")
        send.assert_not_called()

    @override_settings(SELF_HOSTED=False)
    def test_hosted_reports_its_day_but_no_install(self):
        # FAILS if hosted loses its daily rollup, or reports an install.
        with patch(SEND) as send:
            call_command("emit_install_completed")
            call_command("emit_telemetry_heartbeat")
        [(event, distinct_id, props)] = _sent(send)
        self.assertEqual(event, "instance_heartbeat")
        self.assertEqual(props["deployment"], "hosted")
        self.assertEqual(distinct_id, Global.current().instance_id)
        self.assertIs(props["$process_person_profile"], False)

    @override_settings(SELF_HOSTED=False, POSTHOG_API_KEY="")
    def test_hosted_without_its_key_reports_nothing(self):
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
        send.assert_not_called()

    def test_a_send_failure_never_reaches_the_caller(self):
        with patch(SEND, side_effect=RuntimeError("down")), self.assertLogs("telemetry.service", "ERROR"):
            Global.capture_install(TelemetryEvent.INSTALL_COMPLETED)

    def test_turning_it_back_on_says_so_once(self):
        Global.set_enabled(enabled=False)
        with patch(SEND) as send:
            Global.set_enabled(enabled=True)
            Global.set_enabled(enabled=True)
        self.assertEqual([event for event, _, _ in _sent(send)], ["telemetry_enabled"])


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class HeartbeatTests(TestCase):
    def test_one_heartbeat_a_day_however_often_the_tick_runs(self):
        # FAILS if the slot claim stops guarding: an hourly tick would
        # send 24 a day.
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
            call_command("emit_telemetry_heartbeat")
        self.assertEqual(send.call_count, 1)

    def test_the_tick_logs_whether_it_sent(self):
        # FAILS if "is the heartbeat running?" cannot be read from the logs.
        with patch(SEND), self.assertLogs("telemetry", "INFO") as logs:
            call_command("emit_telemetry_heartbeat")
            call_command("emit_telemetry_heartbeat")
        sent = [line.rsplit("sent=", 1)[1] for line in logs.output if "sent=" in line]
        self.assertEqual(sent, ["True", "False"])

    def test_the_operation_says_whether_it_sent(self):
        with patch(SEND):
            self.assertTrue(SendHeartbeatOperation().run())
            self.assertFalse(SendHeartbeatOperation().run())

    def test_one_heartbeat_per_utc_day(self):
        # FAILS if the claim reopens inside a day (the old 20 hour gap sent
        # every 20 to 21 hours and double counted the overlap).
        Global.current()
        day = date(2026, 11, 30)
        self.assertTrue(Global.claim_heartbeat(day=day))
        self.assertFalse(Global.claim_heartbeat(day=day))
        self.assertFalse(Global.claim_heartbeat(day=day - timedelta(days=1)))
        self.assertTrue(Global.claim_heartbeat(day=day + timedelta(days=1)))

    def test_ticks_through_a_day_report_yesterday_once(self):
        sent = []
        for hour, minute in [(0, 30), (12, 30), (23, 30), (24, 30)]:
            tick = datetime(2026, 12, 1, tzinfo=UTC) + timedelta(hours=hour, minutes=minute)
            with patch(SEND) as send, patch("telemetry.operations.send_heartbeat.timezone.now", return_value=tick):
                SendHeartbeatOperation().run()
            sent += [props["day"] for _, _, props in _sent(send)]
        self.assertEqual(sent, ["2026-11-30", "2026-12-01"])

    def test_a_day_counts_exactly_its_own_rows(self):
        # FAILS if the window leaks past either midnight, so summing days
        # in PostHog would count a row twice or miss it.
        sheet = SheetService(account_id=TEST_IDENTITY["account_id"]).create(
            owner_id=TEST_IDENTITY["id"], label="Leads", columns=[], origin=SheetOrigin.MANUAL
        )
        start = datetime(2026, 11, 30, tzinfo=UTC)
        end = start + timedelta(days=1)
        moments = [start - timedelta(milliseconds=1), start, end - timedelta(milliseconds=1), end]
        for i, moment in enumerate(moments):
            SheetRow.objects.create(id=min_ulid_at(moment), sheet_id=sheet.id, rank=f"r{i}", data={})
        self.assertEqual(SheetUsageService.Global.rows_added_between(start, end), 2)

    def test_a_day_counts_its_cells_runs_and_real_deliveries(self):
        # FAILS if a count leaks past the day, or a test delivery counts.
        start = datetime(2026, 11, 30, tzinfo=UTC)
        end = start + timedelta(days=1)
        account = TEST_IDENTITY["account_id"]
        for i, moment in enumerate([start - timedelta(milliseconds=1), start, end - timedelta(milliseconds=1), end]):
            mark = min_ulid_at(moment)
            SheetCellState.objects.create(
                id=mark, account_id=account, sheet_id="s", row_id=f"r{i}", column_key="c", state="filled"
            )
            NodeRun.objects.create(id=mark, account_id=account, node_id="n", kind="agent", rank=f"r{i}", status="done")
            WebhookDelivery.objects.create(
                id=mark, account_id=account, destination_id="d", type="ping", status="ok", test=(i == 2)
            )
        usage = SheetUsageService.Global
        self.assertEqual(usage.cells_by_state_between(start, end), {"filled": 2})
        self.assertEqual(usage.runs_by_status_between(start, end), {"done": 2})
        self.assertEqual(WebhookDeliveryService.Global.count_by_status_between(start, end), {"ok": 1})

    def test_the_heartbeat_carries_counts_and_kinds_only(self):
        # FAILS if a property appears that TELEMETRY.md does not list, or
        # a free-form string rides along.
        with patch(SEND) as send:
            call_command("emit_telemetry_heartbeat")
        [(_, _, props)] = _sent(send)
        stamped = {"version", "deployment", "instance_id", "$process_person_profile"}
        self.assertEqual(set(props) - stamped, set(HeartbeatProps.__annotations__))
        strings = {k for k, v in props.items() if isinstance(v, str)} - stamped
        self.assertEqual(strings, {"day", "os", "arch"})

    def test_the_heartbeat_is_dated_to_the_day_it_reports(self):
        tick = datetime(2026, 12, 1, 0, 30, tzinfo=UTC)
        with patch(SEND) as send, patch("telemetry.operations.send_heartbeat.timezone.now", return_value=tick):
            SendHeartbeatOperation().run()
        self.assertEqual(send.call_args.kwargs["timestamp"].date(), date(2026, 11, 30))


@override_settings(POSTHOG_API_KEY=KEY)
class ActionTests(TestCase):
    def track(self) -> list[tuple[str, str, dict]]:
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            Global.track(person=_Person(), event=TelemetryEvent.SHEET_CREATED, via=TelemetryVia.APP)
        return _sent(send)

    @override_settings(SELF_HOSTED=False)
    def test_hosted_names_the_person(self):
        [(event, distinct_id, props)] = self.track()
        self.assertEqual(event, "sheet_created")
        self.assertEqual(distinct_id, TEST_IDENTITY["id"])
        self.assertEqual(props["$set"], {"email": TEST_IDENTITY["email"]})
        self.assertEqual(props["deployment"], "hosted")
        self.assertEqual(props["via"], "app")

    @override_settings(SELF_HOSTED=False)
    def test_an_action_without_an_email_never_blanks_the_persons(self):
        # FAILS if a machine key's empty email overwrites the person's.
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            person = SimpleNamespace(id=TEST_IDENTITY["id"], email="")
            Global.track(person=person, event=TelemetryEvent.SHEET_CREATED, via=TelemetryVia.API)
        [(_, distinct_id, props)] = _sent(send)
        self.assertEqual(distinct_id, TEST_IDENTITY["id"])
        self.assertNotIn("$set", props)

    @override_settings(SELF_HOSTED=False)
    def test_a_hosted_action_never_reads_or_creates_an_install_row(self):
        # FAILS if hosted queries (or mints) the install's row per action.
        self.assertEqual(len(self.track()), 1)
        self.assertFalse(TelemetrySettings.objects.exists())

    @override_settings(SELF_HOSTED=False, DO_NOT_TRACK=True)
    def test_do_not_track_silences_hosted_actions(self):
        self.assertEqual(self.track(), [])

    @override_settings(SELF_HOSTED=True)
    def test_self_hosted_names_no_one(self):
        # FAILS if a self-hosted action carries the user's id or email.
        [(_, distinct_id, props)] = self.track()
        row = Global.current()
        self.assertEqual(distinct_id, Global.anonymous_user_id(row, TEST_IDENTITY["id"]))
        self.assertNotIn(TEST_IDENTITY["id"], distinct_id)
        self.assertNotIn("$set", props)
        self.assertNotIn(TEST_IDENTITY["email"], str(props))
        self.assertEqual(props["instance_id"], row.instance_id)
        self.assertIs(props["$process_person_profile"], False)

    @override_settings(SELF_HOSTED=True)
    def test_self_hosted_turned_off_sends_no_action(self):
        Global.set_enabled(enabled=False)
        self.assertEqual(self.track(), [])

    def test_a_rolled_back_write_never_counts(self):
        # FAILS if an action is sent for a write that rolled back.
        class _Rollback(Exception):
            pass

        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True) as callbacks:
            try:
                with transaction.atomic():
                    Global.track(person=_Person(), event=TelemetryEvent.SHEET_CREATED, via=TelemetryVia.APP)
                    raise _Rollback
            except _Rollback:
                pass
        self.assertEqual(callbacks, [])
        send.assert_not_called()


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class ViewActionTests(TestCase):
    def setUp(self):
        login_session(self.client)

    def test_creating_a_sheet_in_the_app_is_sent_once(self):
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse("sheets_index"), {"label": "Leads"}, content_type="application/json")
        self.assertEqual(resp.status_code, 201)
        [(event, _, props)] = _sent(send)
        self.assertEqual(event, "sheet_created")
        self.assertEqual(props["origin"], "manual")
        self.assertEqual(props["via"], "app")

    def test_a_refused_column_add_sends_nothing(self):
        # FAILS if an action is tracked before its write succeeded.
        sheet = SheetService(account_id=TEST_IDENTITY["account_id"]).create(
            owner_id=TEST_IDENTITY["id"], label="Leads", columns=[], origin=SheetOrigin.MANUAL
        )
        url = reverse("sheets_columns", args=[sheet.id])
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            first = self.client.post(url, {"label": "Notes", "type": "text"}, content_type="application/json")
            taken = self.client.post(url, {"label": "Notes", "type": "text"}, content_type="application/json")
        self.assertEqual(first.status_code, 200)
        self.assertNotEqual(taken.status_code, 200)
        events = [(event, props["kind"]) for event, _, props in _sent(send)]
        self.assertEqual(events, [("column_added", "plain")])


class AnonymousIdTests(TestCase):
    def test_the_stand_in_is_stable_here_and_differs_elsewhere(self):
        row = Global.current()
        first = Global.anonymous_user_id(row, "01USER")
        self.assertEqual(first, Global.anonymous_user_id(row, "01USER"))
        self.assertNotEqual(first, Global.anonymous_user_id(row, "01OTHER"))
        row.secret = "ab" * 32
        self.assertNotEqual(first, Global.anonymous_user_id(row, "01USER"))


class ViaTests(TestCase):
    def test_a_machine_key_is_the_api_and_a_session_the_app(self):
        self.assertEqual(via(SimpleNamespace(successful_authenticator=MachineTokenAuthentication())), TelemetryVia.API)
        self.assertEqual(via(SimpleNamespace(successful_authenticator=AppSessionAuthentication())), TelemetryVia.APP)


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class AiColumnEventTests(ColumnAgentTestCase):
    def added(self, add) -> dict:
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            add()
        [(_, _, props)] = [e for e in _sent(send) if e[0] == "column_added"]
        return props

    def test_a_column_with_its_own_prompt_says_so_and_names_its_provider(self):
        # FAILS if an AI column's event loses whose agent it runs.
        props = self.added(self.add_column)
        self.assertEqual((props["kind"], props["agent"], props["provider"]), ("ai", "own", "openai_compatible"))

    def test_a_saved_agent_gone_after_the_add_still_answers_201(self):
        # FAILS if the provider lookup for the event can turn a created
        # column into a 500.
        # Only the view's own lookup sees the agent gone; the add itself
        # resolved it first.
        with patch("sheets.views.AgentService") as agents:
            agents.return_value.get.side_effect = AgentNotFound("gone")
            props = self.added(self.add_saved_column)
        self.assertEqual((props["kind"], props["agent"]), ("ai", "saved"))
        self.assertNotIn("provider", props)

    def test_a_column_running_a_saved_agent_says_so(self):
        props = self.added(self.add_saved_column)
        self.assertEqual((props["kind"], props["agent"], props["provider"]), ("ai", "saved", "openai_compatible"))


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class ClientChoiceTests(TestCase):
    def test_install_events_go_inline_and_actions_to_the_background(self):
        # FAILS if a one-off command's event could sit in a queue that
        # dies with it, or a request could wait on PostHog.
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            Global.capture_install(TelemetryEvent.INSTALL_COMPLETED)
            Global.track(person=_Person(), event=TelemetryEvent.SHEET_CREATED, via=TelemetryVia.APP)
        inline = {c.args[0]: c.kwargs["inline"] for c in send.call_args_list}
        self.assertEqual(inline, {"install_completed": True, "sheet_created": False})

    def test_the_inline_client_is_one_short_request(self):
        self.addCleanup(client._clients.clear)
        client._clients.clear()
        with patch("telemetry.client.Posthog") as posthog:
            client._get(inline=True)
            client._get(inline=False)
        inline, background = (c.kwargs for c in posthog.call_args_list)
        self.assertEqual(
            (inline["sync_mode"], inline["timeout"], inline["max_retries"]), (True, INLINE_SEND_TIMEOUT_SECONDS, 0)
        )
        self.assertNotIn("sync_mode", background)
        self.assertIs(inline["disable_geoip"], background["disable_geoip"])


class ActionPropertiesTests(TestCase):
    def test_every_action_event_declares_its_properties(self):
        # FAILS if an action is added without a shape in events.py.
        install = {
            TelemetryEvent.INSTALL_COMPLETED,
            TelemetryEvent.INSTANCE_HEARTBEAT,
            TelemetryEvent.TELEMETRY_ENABLED,
        }
        self.assertEqual(set(ACTION_PROPERTIES), set(TelemetryEvent) - install)

    def test_telemetry_md_lists_exactly_each_events_keys(self):
        # FAILS if TELEMETRY.md and events.py disagree about an event's keys.
        doc = (Path(__file__).resolve().parents[2] / "TELEMETRY.md").read_text()
        for event in ACTION_PROPERTIES:
            [row] = [line for line in doc.splitlines() if line.startswith(f"| `{event.value}` |")]
            properties_cell = row.split("|")[2]
            named = {word for word in re.findall(r"`([a-z_]+)`", properties_cell) if word in declared_keys(event)}
            self.assertEqual(named, set(declared_keys(event)), event)

    @override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
    def test_an_undeclared_property_is_dropped_never_sent(self):
        # FAILS if a view could slip content into an event.
        # The log is checked outermost: the callback runs as the inner
        # block closes.
        with (
            self.assertLogs("telemetry.service", "ERROR"),
            patch(SEND) as send,
            self.captureOnCommitCallbacks(execute=True),
        ):
            Global.track(
                person=_Person(),
                event=TelemetryEvent.SHEET_CREATED,
                via=TelemetryVia.APP,
                properties={"origin": "manual", "label": "Q3 leads"},
            )
        [(_, _, props)] = _sent(send)
        self.assertEqual(props["origin"], "manual")
        self.assertNotIn("label", props)


class LogFilterTests(TestCase):
    def test_a_failed_send_logs_one_line(self):
        # FAILS if a blocked network floods the logs with tracebacks.
        try:
            raise TimeoutError("connect timeout=3")
        except TimeoutError:
            record = logging.LogRecord("posthog", logging.ERROR, __file__, 1, "Error in capture", None, sys.exc_info())
        self.assertTrue(WithoutTraceback().filter(record))
        self.assertIsNone(record.exc_info)
        self.assertEqual(logging.Formatter().format(record), "Error in capture")


_MACHINE_CLAIMS = {
    "active": True,
    "sub": TEST_IDENTITY["id"],
    "account_id": TEST_IDENTITY["account_id"],
    "username": TEST_IDENTITY["email"],
    "aud": ["openbower-core"],
    "scope": "profile",
    "exp": 4102444800,
}


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class ActionEventTests(ColumnAgentTestCase):
    """Each action's view sends its event once, on success, with its
    declared properties."""

    def sent(self, act) -> list[tuple[str, dict]]:
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            act()
        return [(event, props) for event, _, props in _sent(send)]

    def test_a_fill_started_says_whether_it_was_scoped(self):
        self.add_column()
        # FAILS if a fill over every row reports as scoped (the request's
        # "all rows" is 0, not absent).
        whole = self.sent(lambda: post_column_fill(self.client, str(self.sheet.id), "answer"))
        self.assertIn(("fill_started", False), [(e, p.get("scoped")) for e, p in whole])

    def test_a_fill_of_the_first_rows_is_scoped(self):
        self.add_column()
        first = self.sent(lambda: post_column_fill(self.client, str(self.sheet.id), "answer", max_row_count=1))
        self.assertIn(("fill_started", True), [(e, p.get("scoped")) for e, p in first])

    def test_a_csv_import_is_a_sheet_created_from_csv(self):
        upload = io.BytesIO(b"Website,Name\nacme.com,Acme\n")
        upload.name = "prospects.csv"
        [(event, props)] = self.sent(lambda: self.client.post(reverse("sheets_import"), {"file": upload}))
        self.assertEqual((event, props["origin"], props["via"]), ("sheet_created", "csv", "app"))

    def test_a_webhook_column_is_a_column_added(self):
        self.add_column()
        destination, _ = WebhookDestinationService(
            account_id=TEST_IDENTITY["account_id"], user_id=TEST_IDENTITY["id"]
        ).create(label="CRM", url="https://hooks.example.com/in", headers={})
        body = {
            "label": "CRM sync",
            "destination_id": str(destination.id),
            "wait_keys": ["answer"],
            "payload_keys": ["company"],
            "interval_seconds": 3600,
        }
        url = reverse("sheets_columns_webhook", kwargs={"id": str(self.sheet.id)})
        events = self.sent(lambda: self.client.post(url, body, content_type="application/json"))
        self.assertIn(("column_added", "webhook"), [(e, p.get("kind")) for e, p in events])

    def test_an_agent_created_names_its_provider(self):
        body = {"label": "Buyer", "config": CONFIG}
        [(event, props)] = self.sent(
            lambda: self.client.post(reverse("agents_index"), body, content_type="application/json")
        )
        self.assertEqual((event, props["provider"]), ("agent_created", "openai_compatible"))

    def test_a_machine_key_is_the_api_end_to_end(self):
        # FAILS if a request carried by an API key reports via app.
        self.client.cookies.clear()
        caches["default"].clear()
        caches["tokeninfo"].clear()

        def create():
            with patch("resource_server.idp.transport.httpx.get", return_value=FakeResponse(200, _MACHINE_CLAIMS)):
                resp = self.client.post(
                    reverse("sheets_index"),
                    {"label": "Pushed"},
                    content_type="application/json",
                    HTTP_AUTHORIZATION="Bearer obw_test",
                )
            self.assertEqual(resp.status_code, 201, resp.content)

        [(event, props)] = self.sent(create)
        self.assertEqual((event, props["via"]), ("sheet_created", "api"))


@override_settings(POSTHOG_API_KEY=KEY, SELF_HOSTED=True)
class SignalEventTests(TestCase):
    def setUp(self) -> None:
        login_session(self.client)
        install(self, FakeSignals(), FakeIdentity())

    def test_a_custom_signal_is_a_signal_created(self):
        body = {"type": CUSTOM_SIGNAL_TYPE, "label": "Forum mentions", "columns": [{"label": "Title", "type": "text"}]}
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            resp = self.client.post(reverse("signals_index"), body, content_type="application/json")
        self.assertEqual(resp.status_code, 201, resp.content)
        [(event, _, props)] = _sent(send)
        self.assertEqual((event, props["type"]), ("signal_created", CUSTOM_SIGNAL_TYPE))


class StatusTests(TestCase):
    def status(self) -> str:
        out = io.StringIO()
        call_command("telemetry", "status", stdout=out)
        return out.getvalue()

    @override_settings(SELF_HOSTED=False, POSTHOG_API_KEY="")
    def test_hosted_without_a_key_says_off(self):
        # FAILS if status claims sending that does not happen.
        self.assertIn("off (POSTHOG_API_KEY is empty)", self.status())

    @override_settings(SELF_HOSTED=False, POSTHOG_API_KEY=KEY, DO_NOT_TRACK=True)
    def test_hosted_with_do_not_track_says_off(self):
        self.assertIn("off (DO_NOT_TRACK is set)", self.status())

    @override_settings(SELF_HOSTED=True, POSTHOG_API_KEY=KEY)
    def test_a_sending_install_says_on(self):
        self.assertIn("on, pseudonymous", self.status())
