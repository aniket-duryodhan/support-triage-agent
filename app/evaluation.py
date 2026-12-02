"""Offline evaluation: run labelled tickets through the agent and score the decisions."""

import json
from pathlib import Path

from app.agent import TriageAgent
from app.models import Ticket

CASES_PATH = Path(__file__).resolve().parent.parent / "eval" / "cases.json"


def run_eval(agent: TriageAgent, path: Path = CASES_PATH) -> dict:
    cases = json.loads(path.read_text(encoding="utf-8"))
    results = []
    for case in cases:
        ticket = Ticket(**case["ticket"])
        outcome = agent.run(ticket)
        decision = outcome.decision

        category_ok = decision.category.value == case["expected_category"]
        expected_ids = set(case.get("expected_transaction_ids", []))
        ids_ok = expected_ids.issubset(set(decision.transaction_ids))
        results.append({
            "ticket_id": ticket.ticket_id,
            "expected_category": case["expected_category"],
            "got_category": decision.category.value,
            "category_ok": category_ok,
            "transaction_ids_ok": ids_ok,
            "needs_human": decision.needs_human,
            "tool_calls": len(outcome.tool_calls),
            "latency_ms": outcome.latency_ms,
        })

    total = len(results)
    return {
        "total": total,
        "category_accuracy": sum(r["category_ok"] for r in results) / total if total else 0.0,
        "transaction_id_accuracy": sum(r["transaction_ids_ok"] for r in results) / total if total else 0.0,
        "avg_latency_ms": sum(r["latency_ms"] for r in results) // total if total else 0,
        "results": results,
    }
