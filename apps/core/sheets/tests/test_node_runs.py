"""The node-run state machine's provisioning half: a pushed row enqueues
null-run NodeRuns READY (via handle_ingest_event, inside the apply
transaction), the provisioner publishes each to the bus and marks it
QUEUED, and the reclaim scan reclaims a consumer that died mid-run. The broker
is mocked at its client boundary (confluent_kafka.Producer); everything
else (sheets, admission, the task rows) is real.

The claim/run/land half is in test_consume_node_runs.py, which reuses
this module's AutofillHarness.

Run: DJANGO_ENV=test uv run python manage.py test sheets.tests.test_node_runs
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from django.db import IntegrityError
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from jobs.services import JobRunner
from openbower_schema.sheets import AiColumn
from sheets.constants import RowSource
from sheets.rows import rows_without_external_ids

from ..constants import CellSource, NodeRunStatus, StoredCellState
from ..ingest.consumer import handle_ingest_event
from ..ingest.events import IngestEvent
from ..models import NodeRun, SheetRow
from ..nodes.registry import COLUMN_AGENT, WEBHOOK
from ..operations.provision import AutofillProvisionOperation
from ..services import cell_truth
from ..services.node_runs import PROCESSING_STALE_SECONDS, NodeRunFlow
from ..services.sheets import SheetService
from ..services.workflow_reactions import WorkflowReactions
from ..services.workflows import WorkflowService
from .fill_helpers import start_fill
from .test_fill_worker import quick_config

ACCOUNT = "01ACCOUNTAAAAAAAAAAAAAAAAA"
USER = "01USERAAAAAAAAAAAAAAAAAAAA"
AGENT_A = "01AGT" + "A" * 21
AGENT_B = "01AGT" + "B" * 21


class AutofillHarness(TransactionTestCase):
    """Shared setup for the autofill path: TransactionTestCase so a
    worker/consumer opening its own connection (and admission's
    select_for_update) never deadlocks against a test-wrapping
    transaction."""

    def setUp(self) -> None:
        self.sheets = SheetService(account_id=ACCOUNT)

    def _ai_sheet(self, *, rows: int = 2):
        """A sheet with one AI column bound to an agent, built the real
        way: SheetService.create + admission (which mints the ephemeral
        agent, its node, and stamps the column's `fill.node_id`).
        Returns the sheet, the node id the processor will resolve, and
        the fill."""
        sheet = self.sheets.create(
            owner_id=USER,
            label="Prospects",
            columns=[{"kind": "plain", "key": "company", "label": "Company", "type": "text"}],
            origin="manual",
        )
        self.sheets.add_rows(sheet, rows_without_external_ids([{"company": f"seed{n}.com"} for n in range(rows)]))
        with patch("sheets.services.runnable.model_for"):
            _, fill = start_fill(str(sheet.id), account_id=ACCOUNT, user_id=USER, config=quick_config())
        JobRunner(worker_id="test:1").tick()
        sheet.refresh_from_db()
        node_id = next(column.node_id for column in sheet.columns if isinstance(column, AiColumn))
        return sheet, node_id, fill

    def _plain_sheet(self):
        return self.sheets.create(
            owner_id=USER,
            label="Plain",
            columns=[{"kind": "plain", "key": "company", "label": "Company", "type": "text"}],
            origin="manual",
        )

    def _push(self, sheet, rows: list[dict], *, account_id: str = ACCOUNT, sheet_id: str | None = None) -> str:
        event = IngestEvent(
            event_id=f"evt-{SheetRow.objects.count()}-{id(rows)}",
            sheet_id=sheet_id or str(sheet.id),
            account_id=account_id,
            user_id=USER,
            rows=rows_without_external_ids(rows),
            received_at=datetime(2026, 9, 9, 12, 0, tzinfo=UTC),
            source=RowSource.PUSH,
        )
        return handle_ingest_event(event)

    def _null_run_tasks(self):
        return NodeRun.objects.filter(fill_run_id__isnull=True)

    def _new_row_ids(self, sheet, before: set[str]) -> set[str]:
        return {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))} - before


class EnqueueTests(AutofillHarness):
    def test_a_push_to_an_ai_sheet_enqueues_one_ready_task_per_row_and_node(self) -> None:
        sheet, node_id, _ = self._ai_sheet()
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}

        self.assertEqual(self._push(sheet, [{"company": "newco.com"}, {"company": "newco2.io"}]), "applied")

        new_ids = self._new_row_ids(sheet, before)
        tasks = list(self._null_run_tasks())
        # One task per (pushed row, distinct node among the AI columns):
        # two rows, one node => exactly two null-run tasks, born READY.
        self.assertEqual(len(tasks), 2)
        self.assertEqual({t.row_id for t in tasks}, new_ids)
        for task in tasks:
            self.assertIsNone(task.fill_run_id)
            self.assertEqual(task.node_id, node_id)
            self.assertEqual(task.kind, COLUMN_AGENT)
            self.assertEqual(task.account_id, ACCOUNT)
            # Denormalized from the target sheet: an autofill run has no
            # Fill, so its sheet comes off the Sheet it was pushed to.
            self.assertEqual(task.sheet_id, str(sheet.id))
            self.assertEqual(task.status, NodeRunStatus.READY)
            self.assertIsNotNone(task.last_state_change_at)

    def test_a_push_carrying_a_recorded_column_lands_without_that_cell(self) -> None:
        # A recorded column's value and its truth are written together
        # by the landing, and a push writes rows alone, so a value for
        # one never arrives with a row. The push refuses it at the door;
        # an event that reached the bus with one anyway (the key became a
        # workflow column's after the push was checked) skips that cell
        # and lands the rest, since its sender was answered already and a
        # dropped event reaches no one. The column fills the rows as it
        # would any arrival. FAILS if the push stores the value, or if the
        # event is dropped whole.
        sheet, _node_id, _ = self._ai_sheet()
        ai_key = next(c.key for c in sheet.columns if isinstance(c, AiColumn))
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self.assertEqual(
            self._push(sheet, [{"company": "override.com", ai_key: "PINNED"}, {"company": "blank.com"}]),
            "applied",
        )
        new_ids = self._new_row_ids(sheet, before)
        stored = SheetRow.objects.filter(id__in=new_ids).order_by("rank").values_list("data", flat=True)
        self.assertEqual(list(stored), [{"company": "override.com"}, {"company": "blank.com"}])
        self.assertEqual({str(task.row_id) for task in self._null_run_tasks()}, new_ids)

    def test_a_multi_column_agent_skips_a_row_every_column_was_attempted_on(self) -> None:
        # One node (an agent) owns TWO columns and answers both in one
        # run, recording both. A row with a record in both is done,
        # whatever the records say, and re-asking is the user's gesture.
        # A row with a record in ONE is a hand's work (a run never
        # records half a unit), so the node still owes it the rest, and
        # so is a row neither column was attempted on. FAILS if the rule
        # takes any record for the whole unit, which strands the
        # hand-filled row's blank sibling for good.
        sheet = self.sheets.create(
            owner_id=USER,
            label="Multi",
            columns=[{"kind": "plain", "key": "company", "label": "Company", "type": "text"}],
            origin="manual",
        )
        # A real node: the processor that judges the rows is the NODE's.
        node_id = str(WorkflowService(account_id=ACCOUNT).get_or_create_column_agent_node(sheet, agent_id=AGENT_A).id)
        sheet.columns = [
            *sheet.columns,
            {"key": "a", "label": "A", "type": "text", "kind": "ai", "node_id": node_id},
            {"key": "b", "label": "B", "type": "text", "kind": "ai", "node_id": node_id},
        ]
        sheet.save(update_fields=["columns", "updated_at"])
        both, one, neither = self.sheets.add_rows(
            sheet, rows_without_external_ids([{"company": "both.co"}, {"company": "one.co"}, {"company": "neither.co"}])
        )
        attempted = (
            (both, {"a": StoredCellState.FILLED, "b": StoredCellState.NO_ANSWER}, CellSource.NODE),
            (one, {"a": StoredCellState.FILLED}, CellSource.MANUAL),
        )
        for row, states, source in attempted:
            cell_truth.write(
                account_id=ACCOUNT,
                sheet_id=str(sheet.id),
                row_id=str(row.id),
                fill_run_id=None,
                states=states,
                tools={},
                source=source,
            )
        created = WorkflowReactions(account_id=ACCOUNT).trigger(sheet, [both, one, neither])
        self.assertEqual(created, 2)
        self.assertEqual(self._null_run_tasks().filter(row_id=str(neither.id)).count(), 1)
        self.assertEqual(self._null_run_tasks().filter(row_id=str(one.id)).count(), 1)
        self.assertFalse(self._null_run_tasks().filter(row_id=str(both.id)).exists())

    def test_a_push_to_a_two_node_sheet_enqueues_one_task_per_node_for_the_row(self) -> None:
        # Two distinct nodes on one sheet: the one shape where a row owes
        # more than one task, and the only one the task-id message key
        # touches. Both land under the (row, node) key.
        sheet = self.sheets.create(
            owner_id=USER,
            label="Two nodes",
            columns=[{"kind": "plain", "key": "company", "label": "Company", "type": "text"}],
            origin="manual",
        )
        workflows = WorkflowService(account_id=ACCOUNT)
        node_a = str(workflows.get_or_create_column_agent_node(sheet, agent_id=AGENT_A).id)
        node_b = str(workflows.get_or_create_column_agent_node(sheet, agent_id=AGENT_B).id)
        sheet.columns = [
            *sheet.columns,
            {"key": "a", "label": "A", "type": "text", "kind": "ai", "node_id": node_a},
            {"key": "b", "label": "B", "type": "text", "kind": "ai", "node_id": node_b},
        ]
        sheet.save(update_fields=["columns", "updated_at"])
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self.assertEqual(self._push(sheet, [{"company": "both.co"}]), "applied")
        [row_id] = self._new_row_ids(sheet, before)
        self.assertEqual({t.node_id for t in self._null_run_tasks().filter(row_id=row_id)}, {node_a, node_b})

    def test_a_push_to_a_sheet_with_no_ai_columns_enqueues_nothing(self) -> None:
        plain = self._plain_sheet()
        self.assertEqual(self._push(plain, [{"company": "newco.com"}]), "applied")
        self.assertEqual(self._null_run_tasks().count(), 0)

    def test_re_enqueue_of_the_same_row_and_node_is_a_no_op(self) -> None:
        sheet, _, _ = self._ai_sheet()
        created = self.sheets.add_rows(sheet, rows_without_external_ids([{"company": "dupe.com"}]))
        sheet.refresh_from_db()

        first = WorkflowReactions(account_id=ACCOUNT).trigger(sheet, created)
        self.assertEqual(first, 1)
        self.assertEqual(self._null_run_tasks().filter(row_id=str(created[0].id)).count(), 1)

        # The partial unique (row_id, node_id) WHERE fill_run_id IS NULL
        # makes a second enqueue a no-op (bulk_create ignore_conflicts).
        WorkflowReactions(account_id=ACCOUNT).trigger(sheet, created)
        self.assertEqual(self._null_run_tasks().filter(row_id=str(created[0].id)).count(), 1)


@override_settings(INGEST_KAFKA_BOOTSTRAP_SERVERS="kafka:9092")
class ProvisionerTests(AutofillHarness):
    def _run_provisioner(self, producer):
        with patch("confluent_kafka.Producer", return_value=producer):
            AutofillProvisionOperation(worker_id="test:prov", stop=threading.Event()).run(once=True)

    def test_it_publishes_each_ready_task_and_marks_it_queued(self) -> None:
        sheet, _, _ = self._ai_sheet()
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self._push(sheet, [{"company": "target.co"}])
        [row_id] = self._new_row_ids(sheet, before)
        task = self._null_run_tasks().get(row_id=row_id)
        self.assertEqual(task.status, NodeRunStatus.READY)

        producer = MagicMock()
        producer.flush.return_value = 0  # the broker acked
        self._run_provisioner(producer)

        # Published: task id in the value, keyed by task id, on the topic.
        producer.produce.assert_called_once()
        args, kwargs = producer.produce.call_args
        self.assertEqual(args[0], "sheet.fill.autofill")
        self.assertEqual(kwargs["key"], str(task.id).encode())
        self.assertEqual(json.loads(kwargs["value"])["task_id"], str(task.id))
        producer.flush.assert_called_once()

        # And only THEN marked QUEUED.
        task.refresh_from_db()
        self.assertEqual(task.status, NodeRunStatus.QUEUED)
        self.assertIsNotNone(task.queued_at)

    def test_a_failed_publish_backs_off_and_leaves_the_task_ready(self) -> None:
        # Publish-first-then-mark: if the ack never lands, the task must
        # stay READY so the next pass re-picks it (never a QUEUED task no
        # message names). A broker blip backs off rather than crashing the
        # provisioner (resilient like the DatabaseError branch).
        sheet, _, _ = self._ai_sheet()
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self._push(sheet, [{"company": "target.co"}])
        [row_id] = self._new_row_ids(sheet, before)
        task = self._null_run_tasks().get(row_id=row_id)

        producer = MagicMock()
        producer.flush.return_value = 1  # the ack never arrived
        self._run_provisioner(producer)  # backs off, does not raise

        task.refresh_from_db()
        self.assertEqual(task.status, NodeRunStatus.READY)
        self.assertIsNone(task.queued_at)

    def test_mark_queued_no_ops_when_the_task_moved_since_the_page_read(self) -> None:
        # The park race: the provisioner reads a READY task into its page
        # and publishes it, but before the mark runs a consumer claims it
        # and PARKS it (a fast retriable blank). The park returns it to
        # READY, bumps last_state_change_at, AND consumes its message.
        # Marking it QUEUED now would strand it (no message; reclaim skips
        # QUEUED; the provisioner re-picks only READY). The token guard
        # makes the stale mark a no-op, leaving it READY for the next pass.
        sheet, _, _ = self._ai_sheet()
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self._push(sheet, [{"company": "target.co"}])
        [row_id] = self._new_row_ids(sheet, before)
        page_task = self._null_run_tasks().get(row_id=row_id)  # the object the provisioner holds

        # A consumer claims then parks it; the real transitions bump the token.
        flow = NodeRunFlow(worker_id="test:consumer")
        self.assertIsNotNone(flow.claim(str(page_task.id)))
        self.assertTrue(flow.park(str(page_task.id), backoff_seconds=60, result={}))
        parked = self._null_run_tasks().get(id=page_task.id)
        self.assertEqual(parked.status, NodeRunStatus.READY)
        self.assertGreater(parked.last_state_change_at, page_task.last_state_change_at)  # transition re-stamped

        # The provisioner's stale mark carries the old token: it must not fire.
        self.assertFalse(NodeRunFlow.mark_queued(page_task))
        parked.refresh_from_db()
        self.assertEqual(parked.status, NodeRunStatus.READY)
        self.assertIsNone(parked.queued_at)

    def test_settle_restamps_last_state_change_at(self) -> None:
        # Every transition bumps last_state_change_at (the reclaim cursor
        # and audit). Prove SETTLE does: a task claimed long ago and
        # settled now must read fresh from its settle, not its claim, or
        # the reclaim cursor and freshness reads would lag reality.
        sheet, _, _ = self._ai_sheet()
        before = {str(r.id) for r in SheetRow.objects.filter(sheet_id=str(sheet.id))}
        self._push(sheet, [{"company": "settle.co"}])
        [row_id] = self._new_row_ids(sheet, before)
        task = self._null_run_tasks().get(row_id=row_id)

        flow = NodeRunFlow(worker_id="test:consumer")
        self.assertIsNotNone(flow.claim(str(task.id)))
        # Age the claim stamp so the settle's re-stamp is unambiguous.
        aged = timezone.now() - timedelta(seconds=300)
        NodeRun.objects.filter(id=task.id).update(last_state_change_at=aged)
        self.assertTrue(flow.settle(str(task.id), result={}, status=NodeRunStatus.DONE))
        task.refresh_from_db()
        self.assertEqual(task.status, NodeRunStatus.DONE)
        self.assertGreater(task.last_state_change_at, aged)  # settle re-stamped, not left at the aged claim


class ReaperTests(AutofillHarness):
    def test_it_reclaims_a_stale_processing_task_and_leaves_a_fresh_one(self) -> None:
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "a.co"}, {"company": "b.co"}])
        stale, fresh = list(self._null_run_tasks().order_by("id"))

        now = timezone.now()
        # Both PROCESSING under a (now dead or live) consumer; only the
        # stale one is past the window.
        NodeRun.objects.filter(id=stale.id).update(
            status=NodeRunStatus.PROCESSING,
            leased_by="dead:1",
            last_state_change_at=now - timedelta(seconds=PROCESSING_STALE_SECONDS + 60),
        )
        NodeRun.objects.filter(id=fresh.id).update(
            status=NodeRunStatus.PROCESSING,
            leased_by="live:2",
            last_state_change_at=now,
        )

        self.assertEqual(NodeRunFlow.reclaim_stale_processing(), 1)

        stale.refresh_from_db()
        fresh.refresh_from_db()
        self.assertEqual(stale.status, NodeRunStatus.READY)
        self.assertEqual(stale.leased_by, "")
        self.assertIsNone(stale.processing_at)
        # The fresh one is a live run, untouched.
        self.assertEqual(fresh.status, NodeRunStatus.PROCESSING)
        self.assertEqual(fresh.leased_by, "live:2")

    def test_reclaim_never_touches_a_stale_queued_task(self) -> None:
        # Reclaim is PROCESSING-only. A QUEUED task (published, a durable
        # message still names it) is NOT reclaimed even when aged far past
        # the window: re-handing it would duplicate present work, and the
        # consumer's claim CAS already drops a duplicate delivery. FAILS if
        # the scan ever widens to QUEUED or to an age-only filter.
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "queued.co"}])
        (task,) = list(self._null_run_tasks())
        NodeRun.objects.filter(id=task.id).update(
            status=NodeRunStatus.QUEUED,
            last_state_change_at=timezone.now() - timedelta(seconds=PROCESSING_STALE_SECONDS + 600),
        )
        self.assertEqual(NodeRunFlow.reclaim_stale_processing(), 0)  # nothing reclaimed
        task.refresh_from_db()
        self.assertEqual(task.status, NodeRunStatus.QUEUED)  # still QUEUED, untouched

    def test_a_stale_webhook_run_returns_to_deferred_never_ready(self) -> None:
        # A flush that died mid-batch leaves its webhook runs PROCESSING.
        # READY would hand them to the agent worker, which cannot run a
        # webhook; DEFERRED puts them back where the next flush tick
        # finds them, at the window that was already due. FAILS if the
        # reclaim stops branching on kind.
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "a.co"}])
        (agent_run,) = list(self._null_run_tasks())
        now = timezone.now()
        window = now - timedelta(seconds=120)
        stale_at = now - timedelta(seconds=PROCESSING_STALE_SECONDS + 60)
        webhook_run = _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.PROCESSING, not_before=window)
        NodeRun.objects.filter(id__in=[agent_run.id, webhook_run.id]).update(
            status=NodeRunStatus.PROCESSING, leased_by="dead:1", last_state_change_at=stale_at
        )

        self.assertEqual(NodeRunFlow.reclaim_stale_processing(), 2)

        agent_run.refresh_from_db()
        webhook_run.refresh_from_db()
        self.assertEqual(agent_run.status, NodeRunStatus.READY)
        self.assertEqual((webhook_run.status, webhook_run.leased_by, webhook_run.processing_at), ("deferred", "", None))
        self.assertEqual(webhook_run.not_before, window)

    def test_the_agent_pick_never_sees_a_webhook_run(self) -> None:
        # The lane gate the provisioner relies on: a due webhook run in
        # any status the agent lane could otherwise read is invisible to
        # its pick. FAILS if the pick drops its kind filter AND a webhook
        # run ever reaches READY.
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "a.co"}])
        (agent_run,) = list(self._null_run_tasks())
        _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.READY, not_before=None)
        picked = list(NodeRunFlow.iter_ready(limit=10))
        self.assertEqual([t.id for t in picked], [agent_run.id])


def _webhook_run(sheet, row_id: str, *, status: NodeRunStatus, not_before) -> NodeRun:
    return NodeRun.objects.create(
        account_id=ACCOUNT,
        fill_run_id=None,
        node_id="01NODEWEBHOOK" + "0" * 13,
        kind=WEBHOOK,
        row_id=row_id,
        sheet_id=str(sheet.id),
        rank="a0",
        status=status,
        not_before=not_before,
        last_state_change_at=timezone.now(),
    )


class OpenRunKeyTests(AutofillHarness):
    """The automatic lane's idempotency key: one OPEN run per (row,
    node), settled runs being history."""

    def test_a_second_open_run_for_the_row_and_node_is_refused(self) -> None:
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "a.co"}])
        (agent_run,) = list(self._null_run_tasks())
        _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.DEFERRED, not_before=None)
        with self.assertRaises(IntegrityError):
            _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.DEFERRED, not_before=None)

    def test_a_settled_run_lets_the_row_and_node_open_a_new_one(self) -> None:
        sheet, _, _ = self._ai_sheet()
        self._push(sheet, [{"company": "a.co"}])
        (agent_run,) = list(self._null_run_tasks())
        first = _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.DONE, not_before=None)
        second = _webhook_run(sheet, agent_run.row_id, status=NodeRunStatus.DEFERRED, not_before=None)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(NodeRun.objects.filter(kind=WEBHOOK, row_id=agent_run.row_id).count(), 2)

    def test_a_run_with_no_rank_is_refused_at_the_insert(self) -> None:
        # Same shape as the kind: a run with no rank would sort first in
        # every claim forever, so the insert fails instead. Named, so the
        # refusal is this constraint's and not a sibling's.
        with self.assertRaisesMessage(IntegrityError, "node_run_rank_named"):
            NodeRun.objects.create(
                account_id=ACCOUNT,
                fill_run_id=None,
                node_id="01NODERANKLESS" + "0" * 12,
                kind=COLUMN_AGENT,
                row_id="01ROW" + "0" * 21,
                sheet_id="01LIST" + "0" * 20,
                status=NodeRunStatus.READY,
                last_state_change_at=timezone.now(),
            )

    def test_a_run_with_no_kind_is_refused_at_the_insert(self) -> None:
        # The kind is a lane, and a CharField silently stores "" when a
        # writer forgets it; the check constraint makes that an error at
        # the insert instead of a run no lane will ever claim. The rank
        # is given, so the kind is the ONLY thing missing.
        with self.assertRaisesMessage(IntegrityError, "node_run_kind_named"):
            NodeRun.objects.create(
                account_id=ACCOUNT,
                fill_run_id=None,
                node_id="01NODEKINDLESS" + "0" * 12,
                row_id="01ROW" + "0" * 21,
                sheet_id="01LIST" + "0" * 20,
                rank="a0",
                status=NodeRunStatus.READY,
                last_state_change_at=timezone.now(),
            )
