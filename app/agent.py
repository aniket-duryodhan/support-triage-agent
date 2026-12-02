"""Tool-calling triage agent.

Loop: send the ticket + tool schemas to the LLM -> run whatever tools it asks for
-> feed results back -> repeat until it calls submit_triage or hits the step limit.
Guardrails run on the final decision before anything is saved.
"""

import json
import logging
import time

from pydantic import ValidationError

from app import tools
from app.guardrails import apply_guardrails
from app.llm import LlmClient, LlmMessage, ToolCall
from app.models import Category, Priority, Ticket, ToolCallRecord, TriageDecision, TriageResult

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a support triage agent for a UPI payments app.
For each ticket:
1. Use the tools to look up the real transaction data. Never guess transaction ids, amounts or statuses.
2. If the customer gives no transaction id, call get_recent_transactions with their customer id.
3. Quote the refund policy from get_refund_policy when money has to come back to the customer.
4. Finish by calling submit_triage exactly once with:
   - category and priority (high = money debited but not delivered, or account locked),
   - transaction_ids you actually verified with a tool,
   - a one-line summary for the support agent,
   - a short, polite draft reply to the customer.
Set needs_human to true if you are unsure."""


class TriageAgent:
    def __init__(self, llm: LlmClient, max_steps: int = 6):
        self.llm = llm
        self.max_steps = max_steps

    def run(self, ticket: Ticket) -> TriageResult:
        start = time.perf_counter()
        messages: list[dict] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self._render(ticket)},
        ]
        records: list[ToolCallRecord] = []

        for step in range(1, self.max_steps + 1):
            reply = self.llm.complete(messages, tools.TOOL_SCHEMAS)

            if not reply.tool_calls:
                # The model answered in plain text; push it back onto the required path.
                messages.append({"role": "assistant", "content": reply.content or ""})
                messages.append({"role": "user", "content": "Finish by calling submit_triage."})
                continue

            messages.append(self._assistant_message(reply))
            for call in reply.tool_calls:
                args = self._parse_args(call.arguments)

                if call.name == "submit_triage":
                    try:
                        decision = TriageDecision.model_validate(args)
                    except ValidationError as exc:
                        self._tool_reply(messages, call, {"error": "invalid decision",
                                                          "details": exc.errors(include_url=False)})
                        continue
                    decision = apply_guardrails(decision, records)
                    return self._result(ticket, decision, records, step, start)

                result = tools.execute(call.name, args)
                records.append(ToolCallRecord(name=call.name, arguments=args, result=result))
                self._tool_reply(messages, call, result)

        log.warning("Ticket %s hit the %d-step limit; escalating", ticket.ticket_id, self.max_steps)
        fallback = TriageDecision(
            category=Category.OTHER,
            priority=Priority.HIGH,
            summary="Agent could not finish within the step limit.",
            draft_reply="Thanks for reaching out. A support specialist will look into this and get back to you shortly.",
            needs_human=True,
        )
        return self._result(ticket, fallback, records, self.max_steps, start)

    # ---- helpers -----------------------------------------------------------

    @staticmethod
    def _render(ticket: Ticket) -> str:
        return (f"Ticket {ticket.ticket_id} from customer {ticket.customer_id}\n"
                f"Subject: {ticket.subject}\n\n{ticket.body}")

    @staticmethod
    def _parse_args(raw: str) -> dict:
        try:
            parsed = json.loads(raw or "{}")
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _assistant_message(reply: LlmMessage) -> dict:
        return {
            "role": "assistant",
            "content": reply.content,
            "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                for c in reply.tool_calls
            ],
        }

    @staticmethod
    def _tool_reply(messages: list[dict], call: ToolCall, result: dict) -> None:
        messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})

    @staticmethod
    def _result(ticket, decision, records, steps, start) -> TriageResult:
        return TriageResult(
            ticket_id=ticket.ticket_id,
            decision=decision,
            tool_calls=records,
            steps=steps,
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
