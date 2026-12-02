# Support Triage Agent

**An LLM agent that reads payment-support tickets from Kafka, checks real transaction data through tools, and drafts a reply for a human to approve.**

Support teams at payment companies spend most of their time on the same few ticket types: money debited but payment failed, double charges, refunds, account lockouts. This service triages each ticket the way a good support agent would: it looks up the actual transaction, classifies and prioritises the ticket, quotes the right refund policy, and drafts a reply. A human approves or rejects every draft before it is sent.

## How it works

```mermaid
flowchart LR
    A[POST /tickets] --> K[(Kafka topic)]
    K --> W[Consumer]
    W --> I{Already processed?}
    I -->|yes| S[Skip]
    I -->|no| G[Triage agent]
    G <-->|tool calls| T[Payment tools]
    G --> R[Guardrails]
    R --> D[(Redis)]
    D --> H[Human review queue]
```

1. A ticket is published to the `support-tickets` Kafka topic.
2. The consumer claims it in Redis (`SET NX`), so a redelivered message is never triaged twice.
3. The agent loops: LLM picks a tool, the tool runs, the result goes back to the LLM, until it calls `submit_triage`.
4. Guardrails check the decision, then it is saved in Redis and waits in the review queue.

## Features

- **Tool calling with validation:** every tool validates its arguments with Pydantic and returns errors as data, so the agent can recover instead of crashing.
- **Structured output:** the final answer is a `submit_triage` tool call validated against a schema; an invalid decision is sent back to the model to fix.
- **Guardrails:** a decision is escalated to a human if it cites a transaction id no tool returned, is high priority, concerns account access, or the agent hits its step limit.
- **Exactly-once triage:** Redis idempotency keys plus manual Kafka offset commits.
- **Human in the loop:** `/reviews/pending` and `/reviews/{id}` to approve or reject drafts.
- **Evaluation:** `/eval` runs labelled tickets and reports category accuracy, transaction-id accuracy and latency.
- **Offline tests:** 12 unit tests with a scripted fake LLM; no API key needed.

## Tech stack

Python 3.11+ · FastAPI · OpenAI tool calling (gpt-4o-mini) · Pydantic v2 · Apache Kafka (aiokafka) · Redis · Docker Compose · pytest

## Run it locally

```bash
docker compose up -d
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # then put your OpenAI key in .env
set -a && source .env && set +a
uvicorn app.main:app --reload
```

Queue a ticket through Kafka:

```bash
curl -X POST http://localhost:8000/tickets -H "Content-Type: application/json" \
  -d '{"ticket_id":"T-100","customer_id":"CUST1","subject":"Money debited","body":"TXN1001 failed but my money is gone"}'
```

Check the result and the review queue:

```bash
curl http://localhost:8000/triage/T-100
curl http://localhost:8000/reviews/pending
curl -X POST http://localhost:8000/reviews/T-100 -H "Content-Type: application/json" -d '{"approved": true}'
```

Run the evaluation and the unit tests:

```bash
curl -X POST http://localhost:8000/eval
python -m pytest -q
```

Interactive API docs: http://localhost:8000/docs

## Design decisions

| Decision | Why |
| --- | --- |
| Final answer as a tool call | Forces a schema the backend can validate, instead of parsing free text |
| Tool errors returned as data | The model can correct a bad argument on the next step |
| Escalate unverified transaction ids | Stops the model from inventing ids in customer replies |
| Redis `SET NX` before processing | Kafka is at-least-once; this makes triage effectively exactly-once |
| Commit offsets after saving | A crash mid-triage means the ticket is retried, not lost |
| LLM behind an adapter interface | Swap OpenAI for Bedrock or a local model; fake it in tests |

## Roadmap

- Replace mock payment tools with real service calls behind an API client
- Dead-letter topic for tickets that fail repeatedly
- Prometheus metrics for latency, tool errors and escalation rate
- Streamlit review UI for support agents
