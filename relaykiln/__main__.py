"""Command-line interface. Run with python -m relaykiln."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .domain import WorkflowError
from .engine import run
from .store import Store
from .workers import groq_summary


def main(argv=None):
    parser = argparse.ArgumentParser(description="Triage fictional order exceptions.")
    parser.add_argument("--db", default="relaykiln.sqlite3", help="SQLite file (before subcommand)")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="Start or replay a case")
    run_cmd.add_argument("file", type=Path)
    run_cmd.add_argument("--groq", action="store_true",
                         help="Opt in to Groq drafting from fixed fixture facts")
    show_cmd = sub.add_parser("show", help="Inspect a case and its audit trail")
    show_cmd.add_argument("case_id")
    review_cmd = sub.add_parser("review", help="Approve or reject a pending refund")
    review_cmd.add_argument("case_id")
    review_cmd.add_argument("decision", choices=["approve", "reject"])
    review_cmd.add_argument("--by", required=True, help="Reviewer label (not authentication)")
    args = parser.parse_args(argv)
    try:
        store = Store(args.db)
        if args.command == "run":
            with args.file.open("rb") as source:
                raw = source.read(8193)
            if len(raw) > 8192:
                raise WorkflowError("Input JSON is larger than 8 KiB.")
            result = run(store, json.loads(raw), groq_summary if args.groq else None)
        elif args.command == "review":
            result = store.decide(args.case_id, args.decision, args.by)
        else:
            result = store.get(args.case_id)
            if result is None:
                raise WorkflowError("Case not found.")
        print(json.dumps(result, indent=2))
        return 0
    except (WorkflowError, ValueError, OSError, sqlite3.Error) as exc:
        print(f"relaykiln: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
