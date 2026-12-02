"""Agent loop tests with a scripted fake LLM, so they run offline and for free."""

import json

from app.agent import LlmMessage, ToolCall, TriageAgent
from app.models import Category, Priority, Ticket


class ScriptedLlm:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, messages, tool_schemas):
        self.calls += 1
        return self.replies.pop(0)


def call(name, **args):
    return ToolCall(id=f"call_{name}", name=name, arguments=json.dumps(args))


def submit(**overrides):
    decision = {"category": "failed_payment", "priority": "medium", "transaction_ids": ["TXN1001"],
                "summary": "Failed but debited", "draft_reply": "Your money will be reversed in 3-5 days."}
    decision.update(overrides)
    return LlmMessage(None, [call("submit_triage", **decision)])


TICKET = Ticket(ticket_id="T1", customer_id="CUST1", subject="Failed payment", body="TXN1001 failed")


def test_happy_path_uses_tool_then_submits():
    llm = ScriptedLlm([LlmMessage(None, [call("get_transaction_status", transaction_id="TXN1001")]), submit()])
    result = TriageAgent(llm).run(TICKET)
    assert result.decision.category == Category.FAILED_PAYMENT
    assert result.decision.needs_human is False
    assert [r.name for r in result.tool_calls] == ["get_transaction_status"]
    assert result.steps == 2


def test_unverified_transaction_id_is_escalated():
    llm = ScriptedLlm([submit(transaction_ids=["TXN7777"])])
    result = TriageAgent(llm).run(TICKET)
    assert result.decision.needs_human is True


def test_high_priority_always_goes_to_human():
    llm = ScriptedLlm([LlmMessage(None, [call("get_transaction_status", transaction_id="TXN1001")]),
                       submit(priority="high")])
    assert TriageAgent(llm).run(TICKET).decision.needs_human is True


def test_invalid_decision_is_sent_back_and_retried():
    bad = LlmMessage(None, [call("submit_triage", category="not-a-category", priority="medium",
                                 summary="x", draft_reply="y")])
    llm = ScriptedLlm([LlmMessage(None, [call("get_transaction_status", transaction_id="TXN1001")]), bad, submit()])
    result = TriageAgent(llm).run(TICKET)
    assert result.decision.category == Category.FAILED_PAYMENT
    assert llm.calls == 3


def test_plain_text_reply_is_pushed_back_to_tools():
    llm = ScriptedLlm([LlmMessage("I think it failed.", []),
                       LlmMessage(None, [call("get_transaction_status", transaction_id="TXN1001")]), submit()])
    assert TriageAgent(llm).run(TICKET).steps == 3


def test_step_limit_falls_back_to_human():
    looping = [LlmMessage(None, [call("get_transaction_status", transaction_id="TXN1001")])] * 3
    result = TriageAgent(ScriptedLlm(looping), max_steps=3).run(TICKET)
    assert result.decision.needs_human is True
    assert result.decision.priority == Priority.HIGH
    assert result.decision.category == Category.OTHER
