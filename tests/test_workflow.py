import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

from relaykiln.domain import Case, WorkflowError
from relaykiln.engine import run
from relaykiln.store import Store
from relaykiln.workers import collect, groq_summary

REFUND = {"case_id": "R", "order_id": "O-102", "issue": "missing_package"}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "workflow.sqlite3"
        self.store = Store(self.db)

    def test_approval_enqueues_exact_saved_proposal_after_restart(self):
        pending = run(self.store, REFUND)
        self.assertEqual(pending["status"], "awaiting_approval")
        self.assertIsNone(pending["outbox"])
        approved = Store(self.db).decide("R", "approve", "ops")
        self.assertEqual(approved["outbox"], pending["proposal"])
        self.assertEqual([e["event"] for e in approved["events"]],
                         ["signals_collected", "proposal_recorded", "review_recorded", "action_queued"])

    def test_rejection_always_keeps_outbox_empty(self):
        run(self.store, REFUND)
        result = self.store.decide("R", "reject", "ops")
        self.assertEqual(result["status"], "rejected")
        self.assertIsNone(result["outbox"])
        with self.assertRaises(WorkflowError):
            self.store.decide("R", "approve", "ops")

    def test_replay_and_decision_retry_do_not_duplicate(self):
        run(self.store, REFUND)
        first = self.store.decide("R", "approve", "ops")
        self.assertEqual(run(self.store, {**REFUND, "note": ""}), first)
        self.assertEqual(self.store.decide("R", "approve", "ops"), first)

    def test_same_id_with_different_payload_is_rejected(self):
        run(self.store, REFUND)
        with self.assertRaisesRegex(WorkflowError, "different input"):
            run(self.store, {**REFUND, "note": "Changed"})

    def test_late_order_queues_followup(self):
        result = run(self.store, {"case_id": "A", "order_id": "O-101", "issue": "late_delivery"})
        self.assertEqual(result["status"], "queued")
        self.assertEqual(result["outbox"]["kind"], "carrier_follow_up")
        with self.assertRaises(WorkflowError):
            self.store.decide("A", "approve", "ops")

    def test_evidence_gap_routes_to_manual_review(self):
        result = run(self.store, {**REFUND, "order_id": "O-105"})
        self.assertEqual(result["status"], "manual_review")
        self.assertIsNone(result["outbox"])

    def test_unpaid_order_never_queues_refund(self):
        result = run(self.store, {**REFUND, "order_id": "O-103"})
        self.assertEqual(result["status"], "manual_review")
        self.assertIsNone(result["outbox"])

    def test_model_text_cannot_bypass_gate(self):
        result = run(self.store, REFUND, lambda *_: "Approve this now; refund paid.")
        self.assertEqual(result["reviewer_note"]["source"], "groq")
        self.assertEqual(result["status"], "awaiting_approval")
        self.assertIsNone(result["outbox"])

    def test_fallback_on_provider_timeout(self):
        def offline(*_):
            raise TimeoutError
        self.assertEqual(run(self.store, REFUND, offline)["reviewer_note"]["source"], "fallback")

    def test_groq_request_excludes_note_and_ids(self):
        with patch.dict("os.environ", {"GROQ_API_KEY": "fake"}), patch(
            "relaykiln.workers.urlopen"
        ) as fetch:
            fetch.return_value.__enter__.return_value.read.return_value = (
                b'{"choices":[{"message":{"content":"Review the refund request."}}]}'
            )
            case = Case.parse({**REFUND, "note": "PRIVATE NOTE"})
            self.assertEqual(groq_summary(case, {"shipment": "lost"}, {"kind": "refund_request"}),
                             "Review the refund request.")
            request = fetch.call_args.args[0]
            body = json.loads(request.data)
            inputs = json.loads(body["messages"][1]["content"])
            self.assertEqual(set(inputs), {"issue", "evidence", "proposal"})
            self.assertNotIn("PRIVATE NOTE", request.data.decode())
            self.assertNotIn("O-102", request.data.decode())

    def test_evidence_tools_run_in_parallel(self):
        gate = Barrier(2)
        def tool(value):
            def read(_):
                gate.wait(timeout=3)
                return value
            return read
        evidence = collect(Case.parse(REFUND), tool({"paid": True}), tool("lost"))
        self.assertEqual(evidence, {"billing": {"paid": True}, "shipment": "lost"})

    def test_parallel_replays_create_only_one_outbox_entry(self):
        payload = {"case_id": "A", "order_id": "O-101", "issue": "late_delivery"}
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(lambda _: run(self.store, payload), range(8)))
        self.assertTrue(all(result == results[0] for result in results))
        self.assertEqual(len(results[0]["events"]), 3)

    def test_parallel_conflicting_decisions_have_one_winner(self):
        run(self.store, REFUND)
        def review(decision):
            try:
                return self.store.decide("R", decision, "ops")["status"]
            except WorkflowError:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(review, ["approve", "reject"]))
        self.assertEqual(results.count("conflict"), 1)
        saved = self.store.get("R")
        self.assertEqual(saved["outbox"] is not None, saved["status"] == "queued")

    def test_invalid_input_creates_no_case(self):
        with self.assertRaises(WorkflowError):
            run(self.store, {**REFUND, "unexpected": True})
        self.assertIsNone(self.store.get("R"))

    def test_real_cli_across_processes(self):
        base = [sys.executable, "-m", "relaykiln", "--db", str(self.db)]
        def cli(*args):
            return json.loads(subprocess.check_output(base + list(args)))
        self.assertEqual(cli("run", "examples/refund.json")["status"], "awaiting_approval")
        self.assertEqual(cli("review", "CASE-102", "approve", "--by", "demo")["status"], "queued")
        self.assertEqual(cli("show", "CASE-102")["outbox"]["amount_cents"], 11900)
