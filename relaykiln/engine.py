"""Small, explicit state machine for the workflow."""
from dataclasses import asdict
from hashlib import sha256

from .domain import Case
from .store import dumps
from .workers import collect, plan, reviewer_note


def run(store, payload, model=None):
    case = Case.parse(payload)
    fingerprint = sha256(dumps(asdict(case)).encode()).hexdigest()
    existing = store.get(case.case_id, fingerprint)
    if existing is not None:
        return existing
    evidence = collect(case)
    proposal = plan(case, evidence)
    status = {"refund_request": "awaiting_approval",
              "manual_review": "manual_review",
              "carrier_follow_up": "queued"}[proposal["kind"]]
    packet = {"order_id": case.order_id, "issue": case.issue, "evidence": evidence,
              "proposal": {**proposal, "order_id": case.order_id},
              "reviewer_note": reviewer_note(case, evidence, proposal, model)}
    return store.record(case.case_id, fingerprint, status, packet)
