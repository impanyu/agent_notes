"""Generic tool-use agent loop on top of LLMProvider."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from ..llm import LLMProvider, Message, Response, Tool, ToolCall

log = logging.getLogger("agent_notes.agent")

ToolFn = Callable[[dict[str, Any]], Any]  # tool implementation; receives args dict, returns JSON-serializable


@dataclass
class AgentRun:
    final_text: str
    messages: list[Message] = field(default_factory=list)
    tool_calls_made: list[ToolCall] = field(default_factory=list)


class Agent:
    """Generic agent: holds a system prompt, tool definitions + implementations, and runs a tool-use loop."""

    def __init__(
        self,
        *,
        name: str,
        provider: LLMProvider,
        system: str,
        tools: list[Tool],
        impls: dict[str, ToolFn],
        max_iters: int = 6,
    ):
        self.name = name
        self.provider = provider
        self.system = system
        self.tools = tools
        self.impls = impls
        self.max_iters = max_iters

    def run(self, user_text: str, *, prior: list[Message] | None = None) -> AgentRun:
        messages: list[Message] = list(prior or [])
        messages.append(Message(role="user", content=user_text))
        all_tool_calls: list[ToolCall] = []

        for _ in range(self.max_iters):
            resp: Response = self.provider.chat(
                system=self.system,
                messages=messages,
                tools=self.tools,
            )
            messages.append(
                Message(role="assistant", content=resp.text, tool_calls=list(resp.tool_calls))
            )
            if resp.stop_reason != "tool_use" or not resp.tool_calls:
                return AgentRun(final_text=resp.text, messages=messages, tool_calls_made=all_tool_calls)

            for tc in resp.tool_calls:
                all_tool_calls.append(tc)
                fn = self.impls.get(tc.name)
                if fn is None:
                    result_text = json.dumps({"error": f"unknown tool {tc.name}"})
                else:
                    try:
                        result = fn(tc.args or {})
                        result_text = result if isinstance(result, str) else json.dumps(_serializable(result))
                    except Exception as e:
                        log.exception("tool %s failed", tc.name)
                        result_text = json.dumps({"error": str(e), "tool": tc.name})
                messages.append(
                    Message(
                        role="tool",
                        content=result_text,
                        tool_call_id=tc.id,
                        tool_name=tc.name,
                    )
                )

        # max iters reached — return whatever the last assistant text was
        last_text = next(
            (m.content for m in reversed(messages) if m.role == "assistant" and m.content),
            "(no response)",
        )
        return AgentRun(final_text=last_text, messages=messages, tool_calls_made=all_tool_calls)


def _serializable(obj: Any) -> Any:
    from dataclasses import asdict, is_dataclass
    from datetime import datetime
    from enum import Enum

    if is_dataclass(obj):
        return _serializable(asdict(obj))
    if isinstance(obj, Enum):
        return obj.value
    if isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _serializable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_serializable(x) for x in obj]
    return obj
