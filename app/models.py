"""Data shapes shared by the API, the agent and the store."""

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


class Category(str, Enum):
    FAILED_PAYMENT = "failed_payment"
    REFUND_REQUEST = "refund_request"
    DUPLICATE_CHARGE = "duplicate_charge"
    ACCOUNT_ACCESS = "account_access"
    OTHER = "other"


class Priority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ReviewStatus(str, Enum):
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    REJECTED = "rejected"


class Ticket(BaseModel):
    ticket_id: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TriageDecision(BaseModel):
    """What the LLM must return through the submit_triage tool."""

    category: Category
    priority: Priority
    transaction_ids: list[str] = Field(default_factory=list)
    summary: str = Field(min_length=1, max_length=500)
    draft_reply: str = Field(min_length=1, max_length=2000)
    needs_human: bool = False


class ToolCallRecord(BaseModel):
    name: str
    arguments: dict
    result: dict


class TriageResult(BaseModel):
    ticket_id: str
    decision: TriageDecision
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    steps: int
    latency_ms: int
    status: ReviewStatus = ReviewStatus.PENDING_REVIEW
    reviewer_note: str | None = None
