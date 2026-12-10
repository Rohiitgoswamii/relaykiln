# Example run

Captured from the local CLI with synthetic fixtures.

~~~text
$ python -m relaykiln run examples/refund.json
{
  "case_id": "CASE-102",
  "status": "awaiting_approval",
  "evidence": {
    "billing": {
      "amount_cents": 11900,
      "paid": true
    },
    "shipment": "lost"
  },
  "issue": "missing_package",
  "order_id": "O-102",
  "proposal": {
    "amount_cents": 11900,
    "kind": "refund_request",
    "order_id": "O-102",
    "reason": "paid_order_confirmed_lost"
  },
  "reviewer_note": {
    "source": "offline",
    "text": "Proposed refund_request: paid_order_confirmed_lost."
  },
  "events": [
    {
      "event": "signals_collected",
      "detail": {
        "billing": {
          "amount_cents": 11900,
          "paid": true
        },
        "shipment": "lost"
      },
      "at_utc": "2026-12-10T18:21:01.361Z"
    },
    {
      "event": "proposal_recorded",
      "detail": {
        "amount_cents": 11900,
        "kind": "refund_request",
        "order_id": "O-102",
        "reason": "paid_order_confirmed_lost",
        "status": "awaiting_approval"
      },
      "at_utc": "2026-12-10T18:21:01.361Z"
    }
  ],
  "outbox": null
}

$ python -m relaykiln review CASE-102 approve --by ops-demo
{
  "case_id": "CASE-102",
  "status": "queued",
  "evidence": {
    "billing": {
      "amount_cents": 11900,
      "paid": true
    },
    "shipment": "lost"
  },
  "issue": "missing_package",
  "order_id": "O-102",
  "proposal": {
    "amount_cents": 11900,
    "kind": "refund_request",
    "order_id": "O-102",
    "reason": "paid_order_confirmed_lost"
  },
  "reviewer_note": {
    "source": "offline",
    "text": "Proposed refund_request: paid_order_confirmed_lost."
  },
  "events": [
    {
      "event": "signals_collected",
      "detail": {
        "billing": {
          "amount_cents": 11900,
          "paid": true
        },
        "shipment": "lost"
      },
      "at_utc": "2026-12-10T18:21:01.361Z"
    },
    {
      "event": "proposal_recorded",
      "detail": {
        "amount_cents": 11900,
        "kind": "refund_request",
        "order_id": "O-102",
        "reason": "paid_order_confirmed_lost",
        "status": "awaiting_approval"
      },
      "at_utc": "2026-12-10T18:21:01.361Z"
    },
    {
      "event": "review_recorded",
      "detail": {
        "decision": "approve",
        "reviewer": "ops-demo"
      },
      "at_utc": "2026-12-10T18:21:01.423Z"
    },
    {
      "event": "action_queued",
      "detail": {
        "amount_cents": 11900,
        "kind": "refund_request",
        "order_id": "O-102",
        "reason": "paid_order_confirmed_lost"
      },
      "at_utc": "2026-12-10T18:21:01.423Z"
    }
  ],
  "outbox": {
    "amount_cents": 11900,
    "kind": "refund_request",
    "order_id": "O-102",
    "reason": "paid_order_confirmed_lost"
  }
}
~~~
