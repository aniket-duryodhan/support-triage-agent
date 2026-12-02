"""Checks applied to every triage decision before it is saved.

A decision goes to a human when it cites a transaction id that no tool returned,
is high priority, concerns account access, or the model itself was unsure.
"""

import logging

from app.models import Category, Priority, ToolCallRecord, TriageDecision

log = logging.getLogger(__name__)


def apply_guardrails(decision: TriageDecision, records: list[ToolCallRecord]) -> TriageDecision:
    verified = verified_transaction_ids(records)
    unverified = [t for t in decision.transaction_ids if t not in verified]
    needs_human = (
        decision.needs_human
        or bool(unverified)                          # cites an id no tool returned
        or decision.priority == Priority.HIGH         # money or access at stake
        or decision.category == Category.ACCOUNT_ACCESS
    )
    if unverified:
        log.warning("Unverified transaction ids in decision: %s", unverified)
    return decision.model_copy(update={"needs_human": needs_human})


def verified_transaction_ids(records: list[ToolCallRecord]) -> set[str]:
    ids: set[str] = set()
    for record in records:
        result = record.result
        if result.get("found"):
            ids.add(result["transaction_id"])
        for row in result.get("transactions", []):
            ids.add(row["transaction_id"])
    return ids
