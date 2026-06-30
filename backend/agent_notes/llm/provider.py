from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Optional, Protocol

from ..config import Settings


Role = Literal["user", "assistant", "tool"]


@dataclass
class Message:
    role: Role
    content: str = ""
    # for assistant turns that requested tool calls:
    tool_calls: list["ToolCall"] = field(default_factory=list)
    # for "tool" role messages: the result text & which tool_call_id it answers
    tool_call_id: Optional[str] = None
    tool_name: Optional[str] = None


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class Response:
    text: str
    tool_calls: list[ToolCall]
    stop_reason: Literal["end_turn", "tool_use", "max_tokens", "error"]


class LLMProvider(Protocol):
    def chat(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[Tool],
        max_tokens: int = 1024,
    ) -> Response: ...


def build_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(model=settings.llm_model)
    from .mock import MockProvider

    return MockProvider()
