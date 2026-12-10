"""Durable cases, review decisions, audit events, and a demonstration outbox."""
import json
import sqlite3
from contextlib import contextmanager

from .domain import WorkflowError


def dumps(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    case_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL,
    status TEXT NOT NULL, packet TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES runs(case_id),
    event TEXT NOT NULL, detail TEXT NOT NULL,
    at_utc TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE IF NOT EXISTS outbox (
    case_id TEXT PRIMARY KEY REFERENCES runs(case_id), action TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path):
        self.path = path
        with self.connect() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys = ON")
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _event(db, case_id, event, detail):
        db.execute("INSERT INTO audit(case_id,event,detail) VALUES(?,?,?)",
                   (case_id, event, dumps(detail)))

    @staticmethod
    def _enqueue(db, case_id, action):
        db.execute("INSERT INTO outbox VALUES(?,?)", (case_id, dumps(action)))
        Store._event(db, case_id, "action_queued", action)

    @staticmethod
    def _snapshot(db, case_id):
        row = db.execute("SELECT * FROM runs WHERE case_id=?", (case_id,)).fetchone()
        if row is None:
            return None
        events = db.execute("SELECT event, detail, at_utc FROM audit WHERE case_id=? ORDER BY seq",
                            (case_id,)).fetchall()
        action = db.execute("SELECT action FROM outbox WHERE case_id=?", (case_id,)).fetchone()
        return {"case_id": case_id, "status": row["status"], **json.loads(row["packet"]),
                "events": [{**dict(e), "detail": json.loads(e["detail"])} for e in events],
                "outbox": json.loads(action[0]) if action else None}

    def get(self, case_id, fingerprint=None):
        with self.connect() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT fingerprint FROM runs WHERE case_id=?", (case_id,)).fetchone()
            if row and fingerprint is not None and row[0] != fingerprint:
                raise WorkflowError("That case ID already exists with different input.")
            return self._snapshot(db, case_id)

    def record(self, case_id, fingerprint, status, packet):
        with self.connect(write=True) as db:
            prior = db.execute("SELECT fingerprint FROM runs WHERE case_id=?", (case_id,)).fetchone()
            if prior is not None:
                if prior[0] != fingerprint:
                    raise WorkflowError("That case ID already exists with different input.")
                return self._snapshot(db, case_id)
            db.execute("INSERT INTO runs VALUES(?,?,?,?)",
                       (case_id, fingerprint, status, dumps(packet)))
            self._event(db, case_id, "signals_collected", packet["evidence"])
            self._event(db, case_id, "proposal_recorded", {"status": status, **packet["proposal"]})
            if status == "queued":
                self._enqueue(db, case_id, packet["proposal"])
            return self._snapshot(db, case_id)

    def decide(self, case_id, decision, reviewer):
        if decision not in ("approve", "reject") or not reviewer.strip() or len(reviewer) > 80:
            raise WorkflowError("Provide a valid decision and reviewer (1–80 characters).")
        with self.connect(write=True) as db:
            snapshot = self._snapshot(db, case_id)
            if snapshot is None:
                raise WorkflowError("Case not found.")
            reviews = [e["detail"] for e in snapshot["events"] if e["event"] == "review_recorded"]
            if reviews:
                if reviews[0] == {"decision": decision, "reviewer": reviewer}:
                    return snapshot
                raise WorkflowError("This case already has a different review decision.")
            if snapshot["status"] != "awaiting_approval":
                raise WorkflowError("This case is not awaiting approval.")
            db.execute("UPDATE runs SET status=? WHERE case_id=?",
                       ("queued" if decision == "approve" else "rejected", case_id))
            self._event(db, case_id, "review_recorded", {"decision": decision, "reviewer": reviewer})
            if decision == "approve":
                self._enqueue(db, case_id, snapshot["proposal"])
            return self._snapshot(db, case_id)
