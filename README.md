![RelayKiln: Evidence first. Approval on record.](docs/relaykiln.svg)

**RelayKiln turns delivery complaints into traceable operations decisions.** It checks billing and shipment data in parallel, proposes a next step from that evidence, and pauses refund requests for human review. You can close your terminal, come back later, and pick up the same case.

**Python 3.10+ · SQLite · Zero runtime dependencies · Optional Groq**

## Why this exists

A customer says a package never arrived. Billing says they paid. The carrier says it was lost. Those facts support a refund request, but they don't authorize one. RelayKiln makes that distinction explicit: **workers gather facts, policy proposes an action, and a reviewer approves the saved proposal.**

The whole demo runs locally against fictional orders. It does not send messages, issue refunds, or require an API key.

## Run it in two minutes

From an empty folder, with Python 3.10+ and Git installed:

~~~sh
git clone https://github.com/Rohiitgoswamii/relaykiln.git
cd relaykiln
python -m relaykiln run examples/refund.json
python -m relaykiln review CASE-102 approve --by ops-demo
python -m relaykiln show CASE-102
~~~

On Windows, use `py -3` in place of `python` if needed. Run the commands from the repo root. To repeat the walkthrough with fresh state, pass `--db second-demo.sqlite3` **before the subcommand** on every command.

The first command returns `awaiting_approval` and an empty outbox. The review command queues a **simulated** refund request for 11,900 cents. Running the same input again returns the saved case without inserting another action. The `show` command prints the decision, evidence, and UTC audit events.

| Try this | What you should see |
| --- | --- |
| `python -m relaykiln run examples/late.json` | Still in transit: queues a carrier follow-up |
| `python -m relaykiln run examples/missing-evidence.json` | No shipment record: manual review, no outbox write |
| `python -m relaykiln run examples/reject.json` | Lost, paid order: waits for review |
| `python -m relaykiln review CASE-104 reject --by ops-demo` | Rejected: no outbox write |

[A real CLI transcript](docs/sample-run.md) shows the saved evidence and audit data.

## How the handoffs work

~~~mermaid
flowchart LR
    I[Case JSON] --> B[Billing worker]
    I --> C[Fulfillment worker]
    B --> P[Policy planner]
    C --> P
    P -. advisory only .-> N[Reviewer note]
    P -->|Late, in transit| O[(SQLite outbox)]
    P -->|Paid, confirmed lost| Q[(Pending review)]
    P -->|Insufficient evidence| M[Manual review]
    Q --> H{Human decision}
    H -->|Approve| O
    H -->|Reject| R[Closed, no action]
~~~

| Role | What it can do |
| --- | --- |
| Billing worker | Read the order fixture and return payment status and amount in cents |
| Fulfillment worker | Read the independent shipment fixture and return a carrier status |
| Policy planner | Combine evidence and choose one of three bounded proposals |
| Reviewer note | Explain the proposal; optional LLM output has no approval or queue permissions |
| Coordinator and store | Persist the proposal and apply allowed state transitions in SQLite |

The workers have narrow, testable contracts rather than open-ended shell or browser access. The workflow is deterministic by default; only the optional reviewer note uses an LLM.

## Decisions worth discussing in an interview

- **Fan out reads, serialize writes.** Two independent tool calls run concurrently. SQLite serializes review commits so approve/reject races have one winner.
- **Checkpoint at the point that matters.** The engine saves the evidence and exact proposal before returning `awaiting_approval`. On approval, it records the decision and inserts that proposal into the outbox in one transaction.
- **Separate retry from mutation.** A canonical payload fingerprint detects changes under the same case ID. A unique outbox key prevents duplicate rows for the same case. Parallel retries can rerun the read workers or the optional model before one writer wins.
- **Fail closed.** Missing evidence routes to manual review. A malformed or unavailable model response falls back to a deterministic note. No model text changes the action, amount, or state.

## Optional Groq reviewer note

Use a **new database or case ID** so you don't replay an existing offline run. Set the key in your environment; never put it in a fixture or commit.

~~~powershell
$env:GROQ_API_KEY = "your-key"
python -m relaykiln --db groq-demo.sqlite3 run examples/refund.json --groq
~~~

On bash: run `export GROQ_API_KEY="your-key"`, then use the same Python command. Optionally override `GROQ_MODEL`. Opt-in sends the synthetic evidence, issue category, and proposal to [Groq Chat Completions](https://console.groq.com/docs/api-reference); it does not send case IDs, order IDs, or the free-text note. Treat the returned sentence as advisory, even when it sounds confident.

## Tests and layout

~~~sh
python -m unittest discover -s tests -v
~~~

The suite covers parallel reads, process-restart approval, replay/conflict behavior, missing evidence, rejection, model fallback, data minimization, and the actual CLI. The Groq request is tested with a mock, not a live key.

~~~text
relaykiln/
  domain.py       Validate case input
  workers.py      Read evidence, apply policy, draft a note
  engine.py       Connect the steps and persist the review packet
  store.py        SQLite state, audit log, and outbox transactions
  __main__.py     Operator CLI
examples/         Runnable synthetic scenarios
tests/            Workflow and CLI regression tests
docs/             Banner and captured CLI output
~~~

## What this demo does not claim

The outbox is a record of intent, not a delivery service. It has no dispatcher, real payments, authentication, hosted UI, or multi-tenant access. A reviewer name is a local audit label, not verified identity. Idempotency is per case ID; a real refund integration would also deduplicate by payment/refund identity. Before adding real connectors, I'd revalidate payment and shipment state at execution time, authenticate reviewers, and implement delivery retries with provider idempotency keys.
