"""Tools the agent may call.

The payment backend is mocked with in-memory data so the project runs anywhere.
In a real deployment each function would call the payments service's REST API.
Every tool validates its arguments and returns a plain dict, never raises to the LLM.
"""

from pydantic import BaseModel, Field, ValidationError

# ---- mock payments backend -------------------------------------------------

TRANSACTIONS = {
    "TXN1001": {"customer_id": "CUST1", "amount_inr": 2500, "status": "FAILED",
                "reason": "Bank server timeout", "debited": True, "reversal_eta_days": 3},
    "TXN1002": {"customer_id": "CUST1", "amount_inr": 499, "status": "SUCCESS",
                "reason": None, "debited": True, "reversal_eta_days": None},
    "TXN1003": {"customer_id": "CUST2", "amount_inr": 1200, "status": "SUCCESS",
                "reason": None, "debited": True, "reversal_eta_days": None},
    "TXN1004": {"customer_id": "CUST2", "amount_inr": 1200, "status": "SUCCESS",
                "reason": None, "debited": True, "reversal_eta_days": None},
    "TXN1005": {"customer_id": "CUST3", "amount_inr": 799, "status": "PENDING",
                "reason": "Awaiting bank confirmation", "debited": True, "reversal_eta_days": None},
}

REFUND_POLICY = {
    "failed_but_debited": "Auto-reversed to source account within 3-5 working days.",
    "duplicate_charge": "Duplicate debit is refunded within 5 working days after verification.",
    "merchant_refund": "Refunds for successful payments must be raised with the merchant.",
}


# ---- argument schemas ------------------------------------------------------

class TransactionArgs(BaseModel):
    transaction_id: str = Field(pattern=r"^TXN\d{4,}$")


class CustomerArgs(BaseModel):
    customer_id: str = Field(min_length=1, max_length=64)
    limit: int = Field(default=5, ge=1, le=20)


class PolicyArgs(BaseModel):
    topic: str = Field(pattern=r"^(failed_but_debited|duplicate_charge|merchant_refund)$")


# ---- tool implementations --------------------------------------------------

def get_transaction_status(transaction_id: str) -> dict:
    txn = TRANSACTIONS.get(transaction_id)
    if txn is None:
        return {"found": False, "transaction_id": transaction_id}
    return {"found": True, "transaction_id": transaction_id, **txn}


def get_recent_transactions(customer_id: str, limit: int = 5) -> dict:
    rows = [{"transaction_id": tid, **t} for tid, t in TRANSACTIONS.items() if t["customer_id"] == customer_id]
    return {"customer_id": customer_id, "transactions": rows[:limit]}


def get_refund_policy(topic: str) -> dict:
    return {"topic": topic, "policy": REFUND_POLICY[topic]}


REGISTRY = {
    "get_transaction_status": (TransactionArgs, get_transaction_status),
    "get_recent_transactions": (CustomerArgs, get_recent_transactions),
    "get_refund_policy": (PolicyArgs, get_refund_policy),
}


def execute(name: str, arguments: dict) -> dict:
    """Validate and run one tool call. Errors come back as data so the agent can recover."""
    if name not in REGISTRY:
        return {"error": f"unknown tool '{name}'"}
    schema, fn = REGISTRY[name]
    try:
        args = schema.model_validate(arguments)
    except ValidationError as exc:
        return {"error": "invalid arguments", "details": exc.errors(include_url=False)}
    return fn(**args.model_dump())


# ---- schemas sent to the LLM ----------------------------------------------

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "get_transaction_status",
            "description": "Look up one UPI transaction by id, e.g. TXN1001.",
            "parameters": {
                "type": "object",
                "properties": {"transaction_id": {"type": "string"}},
                "required": ["transaction_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_transactions",
            "description": "List a customer's recent transactions. Use when the ticket gives no transaction id.",
            "parameters": {
                "type": "object",
                "properties": {"customer_id": {"type": "string"}, "limit": {"type": "integer"}},
                "required": ["customer_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_refund_policy",
            "description": "Get the official refund policy text to quote in the reply.",
            "parameters": {
                "type": "object",
                "properties": {"topic": {"type": "string",
                                         "enum": ["failed_but_debited", "duplicate_charge", "merchant_refund"]}},
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_triage",
            "description": "Submit the final triage decision. Call this exactly once, as the last step.",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": ["failed_payment", "refund_request",
                                                            "duplicate_charge", "account_access", "other"]},
                    "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                    "transaction_ids": {"type": "array", "items": {"type": "string"}},
                    "summary": {"type": "string"},
                    "draft_reply": {"type": "string"},
                    "needs_human": {"type": "boolean"},
                },
                "required": ["category", "priority", "summary", "draft_reply"],
            },
        },
    },
]
