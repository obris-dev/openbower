"""The async row-push webhook: POST /v1/sheets/{id}/ingest accepts a batch
from a minted machine key (or a session), publishes it to the ingest bus,
and returns 202 WITHOUT appending (a worker does that off the bus). The
interim publisher logs and drops, so these tests also pin that the rows do
NOT land in the sheet yet.

The machine path mocks the hub tokeninfo relay at core's transport
boundary; the session path uses the shared cookie-login helper.

Run: DJANGO_ENV=test uv run python manage.py test sheets.tests.test_ingest
"""

from __future__ import annotations

import json
from unittest.mock import Mock, patch

from django.core.cache import caches
from django.test import TestCase, override_settings
from django.urls import reverse

from common.testing import TEST_IDENTITY, login_session
from sheets.constants import (
    MAX_INGEST_EVENT_ID_LENGTH,
    MAX_INGEST_PROBLEMS,
    MAX_ROWS_PER_ADD,
    MAX_SHEET_ROWS,
    IngestErrorCode,
    SheetOrigin,
)
from sheets.ingest import from_wire
from sheets.models import Sheet
from sheets.serializers import ingest_schema_wire
from sheets.services.sheets import SheetService

_CORE_AUD = "openbower-core"
# Matches TEST_IDENTITY's account, so a session and a machine key resolve to
# the SAME account and reach the same sheet.
_ACCT = "01JQ" + "B" * 22
_USER = "01JQ" + "A" * 22


class _Capture:
    """A stand-in publisher that records what the endpoint published."""

    def __init__(self, sink: list) -> None:
        self.sink = sink

    def publish(self, event) -> None:
        self.sink.append(event)


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json = json_data or {}

    def json(self):
        return self._json


def _claims(**over):
    base = {
        "active": True,
        "sub": _USER,
        "account_id": _ACCT,
        "username": "user@example.com",
        "aud": [_CORE_AUD],
        "scope": "profile",
        "exp": 4102444800,
    }
    base.update(over)
    return base


def _make_sheet() -> str:
    lst = SheetService(account_id=_ACCT).create(
        owner_id=TEST_IDENTITY["id"],
        label="webhook target",
        columns=[{"kind": "plain", "key": "domain", "label": "Domain", "type": "url"}],
        origin=SheetOrigin.MANUAL,
    )
    return str(lst.id)


@override_settings(CORE_AUDIENCE=_CORE_AUD, TOKENINFO_MISS_LIMIT_PER_MINUTE=100000)
class IngestMachineTests(TestCase):
    def setUp(self) -> None:
        caches["default"].clear()
        caches["tokeninfo"].clear()
        self.sheet_id = _make_sheet()

    def _ingest(self, body, token="obw_live", claims=None):
        with patch(
            "resource_server.idp.transport.httpx.get",
            return_value=_FakeResponse(200, claims if claims is not None else _claims()),
        ):
            return self.client.post(
                reverse("sheets_ingest", kwargs={"id": self.sheet_id}),
                body,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )

    def test_machine_key_push_is_accepted_and_published(self):
        captured: list = []
        with patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(captured)):
            resp = self._ingest({"rows": [{"domain": "acme.com"}, {"domain": "example.io"}]})
        self.assertEqual(resp.status_code, 202)
        body = resp.json()
        self.assertEqual(body["accepted"], 2)
        self.assertTrue(body["request_id"])
        # Exactly one event, carrying the rows bound to this sheet + account.
        self.assertEqual(len(captured), 1)
        event = captured[0]
        self.assertEqual(event.sheet_id, self.sheet_id)
        self.assertEqual(event.account_id, _ACCT)
        self.assertEqual([r.cells["domain"] for r in event.rows], ["acme.com", "example.io"])
        self.assertEqual(event.event_id, body["request_id"])

    def test_the_old_path_still_takes_a_key_push(self):
        # API keys pushed to /v1/lists before the rename; the alias keeps
        # that path working, and every name still reverses to /v1/sheets.
        self.assertEqual(reverse("sheets_index"), "/v1/sheets")
        self.assertTrue(reverse("sheets_ingest", kwargs={"id": self.sheet_id}).startswith("/v1/sheets"))
        captured: list = []
        with (
            patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(captured)),
            patch("resource_server.idp.transport.httpx.get", return_value=_FakeResponse(200, _claims())),
        ):
            listed = self.client.get("/v1/lists", HTTP_AUTHORIZATION="Bearer obw_live")
            pushed = self.client.post(
                f"/v1/lists/{self.sheet_id}/ingest",
                {"rows": [{"domain": "acme.com"}]},
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer obw_live",
            )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([item["id"] for item in listed.json()["items"]], [self.sheet_id])
        self.assertEqual(pushed.status_code, 202)
        self.assertEqual([event.sheet_id for event in captured], [self.sheet_id])

    def test_a_caller_supplied_request_id_is_used_as_the_idempotency_key(self):
        captured: list = []
        with patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(captured)):
            resp = self._ingest({"rows": [{"domain": "acme.com"}], "request_id": "caller-key-123"})
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["request_id"], "caller-key-123")
        self.assertEqual(captured[0].event_id, "caller-key-123")

    def test_a_minted_ulid_is_used_when_none_supplied(self):
        captured: list = []
        with patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(captured)):
            resp = self._ingest({"rows": [{"domain": "acme.com"}]})
        minted = resp.json()["request_id"]
        self.assertEqual(len(minted), 26)  # a ULID
        self.assertEqual(captured[0].event_id, minted)

    def test_a_blank_request_id_is_rejected_400(self):
        # A present-but-empty key is a client bug, not a request to mint.
        resp = self._ingest({"rows": [{"domain": "acme.com"}], "request_id": ""})
        self.assertEqual(resp.status_code, 400)

    def test_interim_publisher_does_not_append_rows_yet(self):
        # Honest about async: accepted, but the sheet is unchanged until the
        # worker consumes the bus (a follow-up).
        self._ingest({"rows": [{"domain": "acme.com"}]})
        lst = SheetService(account_id=_ACCT).get(self.sheet_id)
        self.assertEqual(lst.row_count, 0)

    def test_a_foreign_accounts_sheet_is_404(self):
        resp = self._ingest({"rows": [{"domain": "x"}]}, claims=_claims(account_id="01JQ" + "C" * 22))
        self.assertEqual(resp.status_code, 404)

    def test_no_auth_is_401(self):
        resp = self.client.post(
            reverse("sheets_ingest", kwargs={"id": self.sheet_id}),
            {"rows": [{"domain": "x"}]},
            content_type="application/json",
        )
        self.assertEqual(resp.status_code, 401)

    def test_empty_batch_is_400(self):
        resp = self._ingest({"rows": []})
        self.assertEqual(resp.status_code, 400)

    def test_over_cap_batch_is_400(self):
        resp = self._ingest({"rows": [{"domain": "x"}] * (MAX_ROWS_PER_ADD + 1)})
        self.assertEqual(resp.status_code, 400)

    def test_over_length_request_id_is_400(self):
        resp = self._ingest({"rows": [{"domain": "x"}], "request_id": "x" * (MAX_INGEST_EVENT_ID_LENGTH + 1)})
        self.assertEqual(resp.status_code, 400)

    def test_a_publish_failure_is_503_not_a_dropped_202(self):
        from sheets.ingest import IngestPublishError

        class _Boom:
            def publish(self, event):
                raise IngestPublishError("bus down")

        with patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Boom()):
            resp = self._ingest({"rows": [{"domain": "acme.com"}]})
        self.assertEqual(resp.status_code, 503)


class IngestSessionTests(TestCase):
    def setUp(self) -> None:
        login_session(self.client)
        self.sheet_id = self.client.post(
            reverse("sheets_index"),
            {"label": "t", "columns": [{"key": "domain", "label": "Domain", "type": "url"}]},
            content_type="application/json",
        ).json()["id"]

    def test_session_push_is_accepted_and_published(self):
        captured: list = []
        with patch("sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(captured)):
            resp = self.client.post(
                reverse("sheets_ingest", kwargs={"id": self.sheet_id}),
                {"rows": [{"domain": "acme.com"}]},
                content_type="application/json",
            )
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(resp.json()["accepted"], 1)
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0].sheet_id, self.sheet_id)


class IngestValidationTests(TestCase):
    """The push is validated against the sheet's columns BEFORE the 202:
    the async append can never answer the producer, so a bad value or a
    workflow column's key is a 400 it can fix, not a silent store-as-sent,
    and a key no column holds is skipped and named in the receipt."""

    def setUp(self) -> None:
        login_session(self.client)
        self.sheet_id = str(
            SheetService(account_id=_ACCT)
            .create(
                owner_id=TEST_IDENTITY["id"],
                label="typed target",
                columns=[
                    {"kind": "plain", "key": "domain", "label": "Domain", "type": "url"},
                    {"kind": "plain", "key": "score", "label": "Score", "type": "number"},
                    {"kind": "plain", "key": "done", "label": "Done", "type": "checkbox"},
                    {"key": "rank", "label": "Rank", "type": "number", "kind": "ai", "node_id": "01ND" + "A" * 22},
                ],
                origin=SheetOrigin.MANUAL,
            )
            .id
        )

    def _push(self, rows, capture=None):
        with patch(
            "sheets.ingest.accept.get_ingest_publisher", return_value=_Capture(capture if capture is not None else [])
        ):
            return self.client.post(
                reverse("sheets_ingest", kwargs={"id": self.sheet_id}),
                {"rows": rows},
                content_type="application/json",
            )

    def test_a_push_past_the_row_cap_is_refused_before_publish(self):
        # FAILS if a push that cannot fit is accepted: the append refuses the
        # whole batch off the bus, after a 202, and no one hears it.
        Sheet.objects.filter(id=self.sheet_id).update(row_count=MAX_SHEET_ROWS - 1)
        captured: list = []
        refused = self._push([{"score": 1}, {"score": 2}], captured)
        self.assertEqual((refused.status_code, refused.json()["error"]), (409, IngestErrorCode.SHEET_FULL))
        self.assertIn("room for 1 more", refused.json()["detail"])
        self.assertEqual(captured, [])
        fits = self._push([{"score": 1}], captured)
        self.assertEqual((fits.status_code, len(captured)), (202, 1))

    def test_a_bad_number_is_refused_before_publish(self):
        captured: list = []
        resp = self._push([{"score": "banana"}], captured)
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.json()["error"], "ingest_invalid")
        self.assertIn("score", resp.json()["detail"])
        self.assertEqual(captured, [])  # refused up front, never published

    def test_an_unknown_column_is_skipped_and_named_and_the_rest_lands(self):
        # FAILS if one stale key refuses the push: a sender's mapping goes
        # stale whenever a column is deleted, and the cells that still fit
        # must land.
        captured: list = []
        resp = self._push([{"mystery": "x", "score": "7"}, {"mystery": "y"}], captured)
        self.assertEqual(resp.status_code, 202, resp.content)
        self.assertEqual(resp.json()["skipped_columns"], ["mystery"])
        self.assertEqual([row.cells for row in captured[0].rows], [{"score": "7"}, {}])

    def test_a_clean_push_names_no_skipped_columns(self):
        resp = self._push([{"domain": "acme.com"}])
        self.assertEqual(resp.json()["skipped_columns"], [])

    def test_a_row_with_nothing_to_place_is_accepted_empty(self):
        # Its external_id stands: a sender that fixes its mapping deletes
        # the empty row and pushes again.
        captured: list = []
        resp = self._push([{"external_id": "r:1", "cells": {"zeta": "1", "alpha": "2"}}], captured)
        self.assertEqual(resp.status_code, 202, resp.content)
        self.assertEqual((resp.json()["accepted"], resp.json()["skipped_columns"]), (1, ["alpha", "zeta"]))
        self.assertEqual((captured[0].rows[0].cells, captured[0].rows[0].external_id), ({}, "r:1"))

    def test_every_skipped_key_is_named_past_the_problem_cap(self):
        # FAILS if skipped keys share the problem cap: a long push would
        # name only its first few.
        rows = [{f"gone{index:02d}": "x"} for index in range(MAX_INGEST_PROBLEMS + 5)]
        resp = self._push(rows)
        self.assertEqual(resp.status_code, 202, resp.content)
        self.assertEqual(len(resp.json()["skipped_columns"]), MAX_INGEST_PROBLEMS + 5)

    def test_a_bad_value_still_refuses_a_push_that_also_skips(self):
        captured: list = []
        resp = self._push([{"mystery": "x"}, {"score": "banana"}], captured)
        self.assertEqual((resp.status_code, resp.json()["error"]), (400, IngestErrorCode.INGEST_INVALID))
        self.assertNotIn("mystery", resp.json()["detail"])
        self.assertEqual(captured, [])

    def test_a_recorded_column_is_refused_whatever_its_value(self):
        # A column whose cells are recorded is not pushable at all: its
        # value and the record of what filled it are written together by
        # the landing, which a push cannot do. So it is refused in its
        # OWN words before its type is ever considered, and a perfectly
        # typed value is refused the same way. FAILS if a recorded
        # column is merely type-checked (the refusal would then read as
        # a shape complaint, and a well-typed value would be stored).
        for value in ("not-a-number", "42"):
            with self.subTest(value=value):
                captured: list = []
                resp = self._push([{"rank": value}], captured)
                self.assertEqual(resp.status_code, 400)
                self.assertIn("is filled for you", resp.json()["detail"])
                self.assertEqual(captured, [])  # refused up front, never published

    def test_the_push_schema_lists_only_the_columns_no_workflow_fills(self):
        # The schema a producer reads agrees with the refusal above: a
        # workflow column is absent, not listed and then refused.
        schema = ingest_schema_wire(Sheet.objects.get(id=self.sheet_id))
        self.assertEqual([column["key"] for column in schema["columns"]], ["domain", "score", "done"])

    def test_a_well_typed_push_is_accepted(self):
        captured: list = []
        resp = self._push([{"domain": "acme.com", "score": "42"}], captured)
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(len(captured), 1)

    def test_a_json_boolean_lands_as_a_checkbox_value(self):
        # FAILS if a JSON true is refused as "not a valid string": a
        # producer building its JSON natively sends a checkbox that way.
        captured: list = []
        resp = self._push([{"done": True}, {"done": False}], captured)
        self.assertEqual(resp.status_code, 202)
        self.assertEqual([row.cells["done"] for row in captured[0].rows], ["true", "false"])

    def test_a_blank_value_is_not_provided_and_skips_validation(self):
        # Blank is "not provided" (a producer may leave a column for
        # autofill, or just empty), never a type violation.
        captured: list = []
        resp = self._push([{"score": ""}], captured)
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(len(captured), 1)

    def test_a_typed_value_is_normalized_to_the_canonical_form_on_publish(self):
        # cells_for_storage (the shared write transform the POST runs)
        # normalizes (commas stripped, dates canonicalized); the POST
        # publishes that canonical form, so a pushed value stores the SAME
        # shape the fill write path stores (no "1,234" next to "1234").
        captured: list = []
        resp = self._push([{"score": "1,234"}], captured)
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(captured[0].rows[0].cells["score"], "1234")  # not the raw "1,234"

    def test_an_oversized_cell_is_clamped_onto_the_bus_not_published_raw(self):
        # The POST runs cells_for_storage, which clamps to CELL_MAX_LENGTH
        # BEFORE publishing, so the bus carries the stored form, not a raw
        # oversized cell that only gets cut later at add_rows.
        from sheets.constants import CELL_MAX_LENGTH

        captured: list = []
        resp = self._push([{"domain": "x" * (CELL_MAX_LENGTH + 50)}], captured)
        self.assertEqual(resp.status_code, 202)
        self.assertEqual(len(captured[0].rows[0].cells["domain"]), CELL_MAX_LENGTH)  # clamped on the bus

    def test_the_problem_list_is_capped(self):
        # A wholly-malformed push cannot return a 400 as large as itself:
        # the problems are truncated at MAX_INGEST_PROBLEMS.
        from sheets.constants import MAX_INGEST_PROBLEMS

        resp = self._push([{"score": "x"}] * (MAX_INGEST_PROBLEMS + 5))
        self.assertEqual(resp.status_code, 400)
        # one "row N: …" problem per bad row, truncated at the cap
        self.assertEqual(resp.json()["detail"].count("row "), MAX_INGEST_PROBLEMS)


_ACCENTED = "é" * 1000


class IngestMessageSizeTests(TestCase):
    """A push rides the bus as one message: its text as sent (UTF-8), so a
    push within the request limit fits the message limit; one that cannot
    fit is a 413 sent again to no avail, never a 503 retried forever."""

    def setUp(self) -> None:
        login_session(self.client)
        self.sheet_id = str(
            SheetService(account_id=_ACCT)
            .create(
                owner_id=TEST_IDENTITY["id"],
                label="text target",
                columns=[{"kind": "plain", "key": "note", "label": "Note", "type": "text"}],
                origin=SheetOrigin.MANUAL,
            )
            .id
        )

    def _push(self, rows):
        url = reverse("sheets_ingest", kwargs={"id": self.sheet_id})
        return self.client.post(url, {"rows": rows}, content_type="application/json")

    def test_the_bus_carries_text_as_sent(self):
        # FAILS if the message escapes non-ASCII: 1,000 accented characters
        # would ride as 6,000 bytes, three times the push that brought them.
        sent: list = []
        producer = Mock()
        producer.produce.side_effect = lambda topic, key, value, on_delivery: sent.append(value)
        producer.flush.return_value = 0
        with (
            override_settings(INGEST_KAFKA_BOOTSTRAP_SERVERS="kafka:9092"),
            patch.dict("sheets.ingest.publisher._kafka_publishers", clear=True),
            patch("confluent_kafka.Producer", return_value=producer),
        ):
            resp = self._push([{"note": _ACCENTED}])
        self.assertEqual(resp.status_code, 202, resp.content)
        self.assertIn(_ACCENTED.encode(), sent[0])
        self.assertLess(len(sent[0]), 2 * len(_ACCENTED) + 512)
        # The worker reads it back as sent.
        decoded = from_wire(json.loads(sent[0]))
        self.assertEqual(decoded.rows[0].cells["note"], _ACCENTED)

    def test_a_push_too_big_for_one_message_is_a_413(self):
        with override_settings(INGEST_MAX_MESSAGE_BYTES=2048):
            resp = self._push([{"note": _ACCENTED}])
        self.assertEqual(resp.status_code, 413, resp.content)
        self.assertEqual(resp.json()["error"], IngestErrorCode.INGEST_TOO_LARGE)
        self.assertIn("send fewer rows per push", resp.json()["detail"])

    def test_text_that_is_not_unicode_never_reaches_the_encoder(self):
        # FAILS if the request stops refusing an unpaired surrogate: the
        # UTF-8 encode would raise, and the push answer 500.
        resp = self._push([{"note": "a\ud800b"}])
        self.assertEqual(resp.status_code, 400, resp.content)
        self.assertIn("Surrogate", resp.json()["detail"])
