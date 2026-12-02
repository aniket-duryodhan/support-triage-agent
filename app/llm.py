"""LLM client abstraction: the agent talks to this interface, not to a vendor SDK."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON string, exactly as the LLM produced it


@dataclass
class LlmMessage:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)


class LlmClient(Protocol):
    def complete(self, messages: list[dict], tool_schemas: list[dict]) -> LlmMessage: ...


class OpenAIChat:
    """Adapter so the agent does not depend on the OpenAI SDK directly (and tests can fake it)."""

    def __init__(self, api_key: str, model: str):
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self._model = model

    def complete(self, messages: list[dict], tool_schemas: list[dict]) -> LlmMessage:
        response = self._client.chat.completions.create(
            model=self._model, messages=messages, tools=tool_schemas, temperature=0
        )
        msg = response.choices[0].message
        calls = [ToolCall(tc.id, tc.function.name, tc.function.arguments) for tc in (msg.tool_calls or [])]
        return LlmMessage(msg.content, calls)
