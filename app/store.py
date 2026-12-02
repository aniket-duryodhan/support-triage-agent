"""Redis persistence: triage results, the human review queue and idempotency keys."""

from app.models import ReviewStatus, TriageResult

PENDING_SET = "triage:pending"
CLAIM_TTL_SECONDS = 7 * 24 * 3600


class TriageStore:
    def __init__(self, redis_client):
        self.r = redis_client

    def claim(self, ticket_id: str) -> bool:
        """True only for the first worker to see this ticket (Kafka can redeliver)."""
        return bool(self.r.set(f"processed:{ticket_id}", "1", nx=True, ex=CLAIM_TTL_SECONDS))

    def release(self, ticket_id: str) -> None:
        """Undo a claim when processing failed, so a retry can pick the ticket up."""
        self.r.delete(f"processed:{ticket_id}")

    def save(self, result: TriageResult) -> None:
        self.r.set(f"triage:{result.ticket_id}", result.model_dump_json())
        if result.status == ReviewStatus.PENDING_REVIEW:
            self.r.sadd(PENDING_SET, result.ticket_id)
        else:
            self.r.srem(PENDING_SET, result.ticket_id)

    def get(self, ticket_id: str) -> TriageResult | None:
        raw = self.r.get(f"triage:{ticket_id}")
        return TriageResult.model_validate_json(raw) if raw else None

    def pending(self) -> list[TriageResult]:
        results = [self.get(tid) for tid in sorted(self.r.smembers(PENDING_SET))]
        return [r for r in results if r is not None]

    def review(self, ticket_id: str, approved: bool, note: str | None) -> TriageResult | None:
        result = self.get(ticket_id)
        if result is None:
            return None
        result.status = ReviewStatus.APPROVED if approved else ReviewStatus.REJECTED
        result.reviewer_note = note
        self.save(result)
        return result
