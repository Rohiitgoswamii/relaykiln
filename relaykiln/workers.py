"""Tool-backed workers. The optional model can summarize, never authorize."""
import json
import os
from concurrent.futures import ThreadPoolExecutor
from urllib.error import URLError
from urllib.request import Request, urlopen

from .domain import Case

# Synthetic tool fixtures: no customer, payment, or carrier systems are contacted.
ORDERS = {"O-101": (3200, True), "O-102": (11900, True), "O-103": (4500, False),
          "O-104": (2400, True), "O-105": (3100, True)}
SHIPMENTS = {"O-101": "in_transit", "O-102": "lost", "O-103": "delivered",
             "O-104": "lost"}


def billing(order_id):
    row = ORDERS.get(order_id)
    return {"amount_cents": row[0], "paid": row[1]} if row else None


def fulfillment(order_id):
    return SHIPMENTS.get(order_id)


def collect(case, billing_tool=billing, fulfillment_tool=fulfillment):
    """Independent read-only agents can run concurrently."""
    with ThreadPoolExecutor(max_workers=2) as pool:
        payment = pool.submit(billing_tool, case.order_id)
        shipping = pool.submit(fulfillment_tool, case.order_id)
        return {"billing": payment.result(), "shipment": shipping.result()}


def plan(case, evidence):
    """Issue text and model output are deliberately excluded from policy decisions."""
    payment, shipment = evidence["billing"], evidence["shipment"]
    if payment is None or shipment is None:
        return {"kind": "manual_review", "reason": "missing_evidence"}
    if case.issue == "missing_package" and shipment == "lost" and payment["paid"]:
        return {"kind": "refund_request", "amount_cents": payment["amount_cents"],
                "reason": "paid_order_confirmed_lost"}
    if case.issue == "late_delivery" and shipment == "in_transit":
        return {"kind": "carrier_follow_up", "reason": "late_order_still_in_transit"}
    return {"kind": "manual_review", "reason": "policy_has_no_safe_automatic_action"}


def groq_summary(case: Case, evidence, proposal):
    """Send only synthetic-demo decision signals, not IDs or free-text notes."""
    model = os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b")
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise ValueError("GROQ_API_KEY is not set")
    body = {"model": model, "max_completion_tokens": 320,
            "messages": [{"role": "system", "content": "Summarize the supplied evidence "
                          "and proposed action for a support reviewer in one short sentence. "
                          "Do not invent facts or claim the action happened."},
                         {"role": "user", "content": json.dumps(
                             {"issue": case.issue, "evidence": evidence, "proposal": proposal})}]}
    request = Request("https://api.groq.com/openai/v1/chat/completions",
                      data=json.dumps(body).encode(), method="POST",
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urlopen(request, timeout=10) as response:
        content = json.load(response)["choices"][0]["message"]["content"]
    return content


def reviewer_note(case, evidence, proposal, model=None):
    if model is not None:
        try:
            result = model(case, evidence, proposal)
            if isinstance(result, str) and 0 < len(result.strip()) <= 400:
                return {"source": "groq", "text": result.strip()}
        except (URLError, OSError, ValueError, KeyError, TypeError, IndexError):
            pass
    return {"source": "offline" if model is None else "fallback",
            "text": f"Proposed {proposal['kind']}: {proposal['reason']}."}
