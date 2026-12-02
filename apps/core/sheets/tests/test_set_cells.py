"""A person setting cells on a row: the values replace what is there,
the type refuses what does not fit, a blank clears its cell (the value
and its record go, so it reads as never attempted), and a hand-filled
AI cell is recorded as the person's and completes the barriers waiting
on it.

Run: DJANGO_ENV=test uv run python manage.py test sheets.tests.test_set_cells
"""

from __future__ import annotations

from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from agents.services import AgentService
from openbower_kernel.fields import new_ulid
from openbower_schema.agents import AgentConfig, AgentOutput, AgentTools
from openbower_schema.sheets import AiColumn
from sheets.rows import rows_without_external_ids
from webhooks.services import WebhookDestinationService

from ..constants import CellSource, StoredCellState
from ..models import NodeRun, SheetCellState
from ..nodes.column_agent import ColumnAgent
from ..nodes.entry import Entry
from ..operations.set_cells import SetCellsOperation, SetRowsCellsOperation
from ..services import cell_truth
from ..services.ai_columns import AiColumnService
from ..services.cell_states import CellStateService
from ..services.fills import FillService
from ..services.sheets import (
    CellColumnUnknown,
    CellImmutable,
    CellNotWritable,
    CellTypeRefused,
    RowNotFound,
    SheetService,
)
from ..services.webhook_columns import WebhookColumnService
from ..services.workflow_reactions import WorkflowReactions
from ..services.workflows import WorkflowService
from .fill_helpers import chain_behind

ACCOUNT = "01ACCOUNTAAAAAAAAAAAAAAAAA"
USER = "01USERAAAAAAAAAAAAAAAAAAAA"

_CONFIG = AgentConfig(
    prompt="Find the answer for {{company}}",
    provider="openai_compatible",
    source="ollama",
    model="test-model",
    tools=AgentTools(),
    outputs=[AgentOutput(key="answer", label="Answer", type="text")],
)


class SetCellsTests(TestCase):
    def setUp(self) -> None:
        self.sheets = SheetService(account_id=ACCOUNT)
        self.sheet = self.sheets.create(
            owner_id=USER,
            label="Prospects",
            columns=[
                {"kind": "plain", "key": "company", "label": "Company", "type": "text"},
                {"kind": "plain", "key": "employees", "label": "Employees", "type": "number"},
            ],
            origin="manual",
        )
        self.row, self.other = self.sheets.add_rows(
            self.sheet,
            rows_without_external_ids([{"company": "acme.com", "employees": "10"}, {"company": "example.io"}]),
        )
        patcher = patch("sheets.services.runnable.model_for")
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_cells(self, cells: dict[str, str], row_id: str = ""):
        self.sheet.refresh_from_db()
        return SetCellsOperation(
            account_id=ACCOUNT, target_sheet=self.sheet, row_id=row_id or str(self.row.id), cells=cells
        ).run()

    def add_ai_column(self) -> str:
        AiColumnService(account_id=ACCOUNT, user_id=USER).add(str(self.sheet.id), config=_CONFIG, agent_id="")
        self.sheet.refresh_from_db()
        return next(column.node_id for column in self.sheet.columns if column.key == "answer")

    def test_a_value_replaces_what_the_cell_held(self):
        report = self.set_cells({"company": "Acme Holdings", "employees": "12"})
        self.assertEqual(report.row.data, {"company": "Acme Holdings", "employees": "12"})
        self.assertEqual(report.queued, 0)
        self.other.refresh_from_db()
        self.assertEqual(self.other.data, {"company": "example.io"})

    def test_a_value_outside_the_type_is_refused_and_nothing_is_written(self):
        with self.assertRaises(CellTypeRefused) as refused:
            self.set_cells({"company": "Acme Holdings", "employees": "lots"})
        self.assertIn("Employees", str(refused.exception))
        self.row.refresh_from_db()
        self.assertEqual(self.row.data, {"company": "acme.com", "employees": "10"})

    def test_an_unknown_column_and_a_gone_row_are_refused(self):
        with self.assertRaises(CellColumnUnknown):
            self.set_cells({"revenue": "1"})
        with self.assertRaises(RowNotFound):
            self.set_cells({"company": "Acme"}, row_id=new_ulid())

    def test_a_blank_clears_the_cell_beside_a_value(self):
        report = self.set_cells({"company": "Acme Holdings", "employees": "  "})
        self.assertEqual(report.row.data, {"company": "Acme Holdings"})
        self.row.refresh_from_db()
        self.assertEqual(self.row.data, {"company": "Acme Holdings"})

    def test_a_cleared_ai_cell_is_left_to_fill_and_nothing_runs_it(self):
        self.add_ai_column()
        self.set_cells({"answer": "Widgets"})
        cells = CellStateService(account_id=ACCOUNT)
        row_id = str(self.row.id)
        attempted = cells.attempted_row_ids(str(self.sheet.id), row_ids=[row_id], column_keys=["answer"])
        self.assertEqual(attempted, {row_id})
        runs_before = NodeRun.objects.count()
        report = self.set_cells({"answer": ""})
        self.assertNotIn("answer", report.row.data)
        # FAILS if the record outlives the value: the row would read as
        # attempted and no fill would ever reach the cell again.
        self.assertFalse(SheetCellState.objects.filter(row_id=row_id, column_key="answer").exists())
        self.assertEqual(cells.attempted_row_ids(str(self.sheet.id), row_ids=[row_id], column_keys=["answer"]), set())
        # A clear asks for nothing: the person asks for the run.
        self.assertEqual((report.queued, NodeRun.objects.count()), (0, runs_before))

    def test_a_clear_of_an_empty_cell_is_harmless(self):
        stamped = self.other.updated_at
        report = self.set_cells({"employees": ""}, row_id=str(self.other.id))
        self.assertEqual(report.row.data, {"company": "example.io"})
        self.other.refresh_from_db()
        self.assertEqual(self.other.updated_at, stamped)

    def test_a_clear_stamps_the_row(self):
        stamped = self.row.updated_at
        self.set_cells({"employees": ""})
        self.row.refresh_from_db()
        self.assertGreater(self.row.updated_at, stamped)

    def test_a_clear_beside_a_refused_value_writes_neither(self):
        # The clear runs first in the same transaction: FAILS if a later
        # refusal does not roll it back.
        with self.assertRaises(CellTypeRefused):
            self.set_cells({"company": "", "employees": "lots"})
        self.row.refresh_from_db()
        self.assertEqual(self.row.data, {"company": "acme.com", "employees": "10"})

    def test_a_record_without_a_value_is_cleared(self):
        # An unverified cell: the record holds the dropped answer, the row
        # holds nothing. Clearing it leaves the cell never attempted.
        self.add_ai_column()
        row_id = str(self.row.id)
        cell_truth.write(
            account_id=ACCOUNT,
            sheet_id=str(self.sheet.id),
            row_id=row_id,
            fill_run_id=new_ulid(),
            states={"answer": StoredCellState.UNVERIFIED},
            tools={},
            source=CellSource.NODE,
        )
        self.set_cells({"answer": ""})
        self.assertFalse(SheetCellState.objects.filter(row_id=row_id, column_key="answer").exists())

    def test_a_cleared_cell_drops_out_of_the_row_states(self):
        # What the PATCH answers with: the view reads the row's states
        # through this reader after the write.
        # A blank verdict: the wire carries no state for a filled cell.
        self.add_ai_column()
        cell_truth.write(
            account_id=ACCOUNT,
            sheet_id=str(self.sheet.id),
            row_id=str(self.row.id),
            fill_run_id=new_ulid(),
            states={"answer": StoredCellState.NO_EVIDENCE},
            tools={},
            source=CellSource.NODE,
        )
        fills = FillService(account_id=ACCOUNT)
        self.assertIn("answer", fills.cell_states_for_rows(self.sheet, [self.row]).get(str(self.row.id), {}))
        report = self.set_cells({"answer": ""})
        self.assertNotIn("answer", fills.cell_states_for_rows(self.sheet, [report.row]).get(str(self.row.id), {}))

    def test_a_clear_on_an_immutable_column_is_refused(self):
        sheet = self.sheets.create(
            owner_id=USER,
            label="Pushed",
            columns=[{"kind": "plain", "key": "company", "label": "Company", "type": "text", "immutable": True}],
            origin="manual",
        )
        (row,) = self.sheets.add_rows(sheet, rows_without_external_ids([{"company": "acme.com"}]))
        with self.assertRaises(CellImmutable):
            SetCellsOperation(account_id=ACCOUNT, target_sheet=sheet, row_id=str(row.id), cells={"company": ""}).run()
        row.refresh_from_db()
        self.assertEqual(row.data, {"company": "acme.com"})

    def test_a_clear_only_body_on_a_gone_row_is_not_found(self):
        with self.assertRaises(RowNotFound):
            self.set_cells({"company": ""}, row_id=new_ulid())

    def test_a_webhook_column_takes_no_value(self):
        self.add_ai_column()
        destinations = WebhookDestinationService(account_id=ACCOUNT, user_id=USER)
        destination, _ = destinations.create(label="CRM", url="https://hooks.example.com/in", headers={})
        WebhookColumnService(account_id=ACCOUNT, user_id=USER).add(
            str(self.sheet.id),
            label="CRM sync",
            destination_id=str(destination.id),
            wait_keys=["answer"],
            payload_keys=["company"],
            interval_seconds=3600,
        )
        with self.assertRaises(CellNotWritable):
            self.set_cells({"crm_sync": "sent"})

    def test_a_hand_filled_ai_cell_is_recorded_as_the_persons(self):
        # Over a run's own record: the paste re-attributes the cell to
        # the person and drops the run it was credited to, so the
        # drawer names the right author. FAILS if the ledger's upsert
        # keeps either from the record it found.
        self.add_ai_column()
        cell_truth.write(
            account_id=ACCOUNT,
            sheet_id=str(self.sheet.id),
            row_id=str(self.row.id),
            fill_run_id=new_ulid(),
            states={"answer": StoredCellState.FILLED},
            tools={},
            source=CellSource.NODE,
        )
        report = self.set_cells({"answer": "42"})
        self.assertEqual(report.row.data["answer"], "42")
        record = SheetCellState.objects.get(row_id=str(self.row.id), column_key="answer")
        self.assertEqual(record.state, StoredCellState.FILLED)
        self.assertEqual(record.source, CellSource.MANUAL)
        self.assertIsNone(record.fill_run_id)

    def test_pasting_the_value_already_there_leaves_the_record_alone(self):
        # The record's stamp is when the row completed as far as a
        # barrier is concerned, so an unchanged paste must not move it,
        # nor tell the workflow anything. FAILS if the landing counts
        # an unchanged overwrite as written.
        self.add_ai_column()
        self.set_cells({"answer": "by hand"})
        record = SheetCellState.objects.get(row_id=str(self.row.id), column_key="answer")
        report = self.set_cells({"answer": "by hand"})
        self.assertEqual(report.queued, 0)
        again = SheetCellState.objects.get(row_id=str(self.row.id), column_key="answer")
        self.assertEqual(again.updated_at, record.updated_at)
        self.assertEqual(report.row.data["answer"], "by hand")

    def test_a_hand_filled_ai_cell_completes_the_barrier_waiting_on_it(self):
        # The barrier half of what a run's answer owes the workflow,
        # owed by the hand too: the node behind the barrier gets its run
        # for this row and no other. FAILS if the operation lands
        # without completing.
        upstream = self.add_ai_column()
        chained = chain_behind(self.sheet, upstream_node_id=upstream, key="later")
        report = self.set_cells({"answer": "42"})
        self.assertEqual(report.queued, 1)
        runs = NodeRun.objects.filter(node_id=str(chained.id))
        self.assertEqual([run.row_id for run in runs], [str(self.row.id)])

    def test_a_hand_filled_cell_never_runs_the_node_behind_it(self):
        # One cell of a row that may still be being edited: the next
        # node on the path waits for the person to ask. FAILS if the
        # operation advances (rule 1) instead of completing (rule 2).
        def agent(label: str, key: str):
            config = AgentConfig(
                prompt="Find the answer for {{company}}",
                provider="openai_compatible",
                source="ollama",
                model="test-model",
                tools=AgentTools(),
                outputs=[AgentOutput(key=key, label=label, type="text")],
            )
            return AgentService(account_id=ACCOUNT).create(owner_id=USER, label=label, config=config)

        first, second = agent("First", "first"), agent("Second", "second")
        _, nodes = WorkflowService(account_id=ACCOUNT).create_path(
            self.sheet, [Entry(), ColumnAgent(agent_id=str(first.id)), ColumnAgent(agent_id=str(second.id))]
        )
        self.sheet.columns = [
            *self.sheet.columns,
            AiColumn(key="first", label="First", type="text", node_id=str(nodes[1].id)),
            AiColumn(key="second", label="Second", type="text", node_id=str(nodes[2].id)),
        ]
        self.sheet.save(update_fields=["columns", "updated_at"])
        report = self.set_cells({"first": "by hand"})
        self.assertEqual(report.row.data["first"], "by hand")
        self.assertEqual(report.queued, 0)
        self.assertEqual(NodeRun.objects.filter(node_id=str(nodes[2].id)).count(), 0)

    def test_a_node_still_owes_a_row_whose_other_outputs_a_hand_did_not_fill(self):
        # An agent's columns are one unit, recorded together by its run,
        # so a record in only some of them is a hand's work and the node
        # owes the row the rest. FAILS if "attempted" reads any record
        # as the whole unit (the half-filled row would be skipped for
        # good, and no gesture could ask for the rest).
        two_outputs = _CONFIG.model_copy(
            update={
                "outputs": [
                    AgentOutput(key="answer", label="Answer", type="text"),
                    AgentOutput(key="detail", label="Detail", type="text"),
                ]
            }
        )
        AiColumnService(account_id=ACCOUNT, user_id=USER).add(str(self.sheet.id), config=two_outputs, agent_id="")
        self.sheet.refresh_from_db()
        node_id = next(column.node_id for column in self.sheet.columns if column.key == "answer")
        self.set_cells({"answer": "by hand"})
        self.set_cells({"answer": "both", "detail": "by hand"}, row_id=str(self.other.id))
        reactions = WorkflowReactions(account_id=ACCOUNT)
        self.assertEqual(reactions.trigger(self.sheet, [self.row]), 1)
        self.assertEqual(reactions.trigger(self.sheet, [self.other]), 0)
        runs = NodeRun.objects.filter(node_id=node_id)
        self.assertEqual([run.row_id for run in runs], [str(self.row.id)])


class SetRowsCellsTests(TestCase):
    """Many rows in one write: the gesture is one transaction. The same
    sheet as the one-row tests, without running those again."""

    setUp = SetCellsTests.setUp
    add_ai_column = SetCellsTests.add_ai_column

    def set_many(self, rows: list[tuple[str, dict[str, str]]]):
        self.sheet.refresh_from_db()
        return SetRowsCellsOperation(account_id=ACCOUNT, target_sheet=self.sheet, rows=rows).run()

    def test_a_hand_filled_ai_column_completes_its_barriers_once_for_every_row(self):
        node_id = self.add_ai_column()
        rows = [(str(self.row.id), {"answer": "Widgets"}), (str(self.other.id), {"answer": "Gadgets"})]
        with patch.object(WorkflowReactions, "complete", return_value=0) as complete:
            report = self.set_many(rows)
        # FAILS if each row asks the workflow on its own, or a row is left out.
        complete.assert_called_once()
        self.assertEqual(complete.call_args.kwargs["from_node_id"], node_id)
        self.assertEqual(sorted(complete.call_args.kwargs["row_ids"]), sorted([str(self.row.id), str(self.other.id)]))
        self.assertEqual([row.data["answer"] for row in report.rows], ["Widgets", "Gadgets"])

    def test_a_row_whose_every_value_misfits_keeps_what_it_had(self):
        report = self.set_many([(str(self.row.id), {"employees": "lots"})])
        self.assertEqual([skip.column_key for skip in report.skipped], ["employees"])
        self.row.refresh_from_db()
        self.assertEqual(self.row.data, {"company": "acme.com", "employees": "10"})

    def test_a_refused_column_writes_nothing_on_any_row(self):
        with self.assertRaises(CellColumnUnknown):
            self.set_many([(str(self.row.id), {"company": "Acme Holdings"}), (str(self.other.id), {"revenue": "1"})])
        self.row.refresh_from_db()
        self.assertEqual(self.row.data["company"], "acme.com")

    def test_the_statements_do_not_grow_with_the_rows(self):
        many = self.sheets.add_rows(self.sheet, rows_without_external_ids([{"company": "x", "employees": "1"}] * 20))

        def statements(count: int, cells: dict[str, str]) -> int:
            with CaptureQueriesContext(connection) as captured:
                self.set_many([(str(row.id), dict(cells)) for row in many[:count]])
            return len(captured.captured_queries)

        # FAILS if a write, a clear or a refused value costs a statement
        # per row: a 1,024-row paste would be thousands inside one lock.
        for cells in ({"company": "y"}, {"company": "z", "employees": ""}, {"company": "q", "employees": "lots"}):
            self.assertEqual(statements(2, cells), statements(20, cells), cells)

    def test_a_refused_value_on_an_ai_column_leaves_no_record_behind(self):
        scored = AgentConfig(
            prompt="Score {{company}}",
            provider="openai_compatible",
            source="ollama",
            model="test-model",
            tools=AgentTools(),
            outputs=[AgentOutput(key="score", label="Score", type="number")],
        )
        AiColumnService(account_id=ACCOUNT, user_id=USER).add(str(self.sheet.id), config=scored, agent_id="")
        row_id = str(self.row.id)
        report = self.set_many([(row_id, {"score": "lots", "company": "Acme Holdings"})])
        self.assertEqual([skip.column_key for skip in report.skipped], ["score"])
        self.assertEqual(report.rows[0].data["company"], "Acme Holdings")
        # FAILS if the batch with the misfit is not rolled back before it
        # lands again: its type-mismatch record would outlive the refusal,
        # and the cell would read as the agent's mismatch.
        self.assertFalse(SheetCellState.objects.filter(row_id=row_id, column_key="score").exists())

    def test_rows_clearing_different_columns_lose_only_their_own_records(self):
        self.add_ai_column()
        first, other = str(self.row.id), str(self.other.id)
        self.set_many([(first, {"answer": "Widgets"}), (other, {"answer": "Gadgets"})])
        self.set_many([(first, {"answer": "", "company": ""}), (other, {"company": ""})])
        # FAILS if the clears are pooled into one set of columns for every
        # row: the other row's answer record would go with the first's.
        self.assertFalse(SheetCellState.objects.filter(row_id=first, column_key="answer").exists())
        self.assertTrue(SheetCellState.objects.filter(row_id=other, column_key="answer").exists())

    def test_every_row_is_locked_first_in_one_statement(self):
        rows = [str(self.row.id), str(self.other.id)]
        # The blank sits on the row with the higher id: a clear that locked
        # it alone, before the landing locked both, would hold rows out of
        # id order.
        blank_on, valued = max(rows), min(rows)
        with CaptureQueriesContext(connection) as captured:
            self.set_many([(valued, {"company": "Acme"}), (blank_on, {"company": "Example", "employees": ""})])
        locks = [query["sql"] for query in captured.captured_queries if "FOR UPDATE" in query["sql"]]
        # FAILS if any lock comes before the one that names every row: two
        # writers would then take the same rows in different orders.
        self.assertTrue(locks)
        for row_id in rows:
            self.assertIn(row_id, locks[0])
