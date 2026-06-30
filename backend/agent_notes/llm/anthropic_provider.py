"""Real Anthropic Claude provider.

Uses the official `anthropic` SDK. Caches the system prompt and tool defs.
"""
from __future__ import annotations

import os
import uuid
from typing import Any

from .provider import Message, Response, Tool, ToolCall


class AnthropicProvider:
    def __init__(self, model: str = "claude-sonnet-4-6"):
        from anthropic import Anthropic  # imported lazily so mock-only setups don't need the dep

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError(
                "AGENT_NOTES_LLM_PROVIDER=anthropic but ANTHROPIC_API_KEY is not set"
            )
        self._client = Anthropic(api_key=api_key)
        self._model = model

    @staticmethod
    def _to_anthropic_messages(messages: list[Message]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if m.role == "user":
                out.append({"role": "user", "content": [{"type": "text", "text": m.content}]})
            elif m.role == "assistant":
                content: list[dict] = []
                if m.content:
                    content.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    content.append(
                        {"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.args}
                    )
                out.append({"role": "assistant", "content": content or [{"type": "text", "text": ""}]})
            elif m.role == "tool":
                # Anthropic encodes tool results as user-role messages with tool_result blocks.
                out.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": m.tool_call_id or "",
                                "content": m.content,
                            }
                        ],
                    }
                )
        return out

    @staticmethod
    def _to_anthropic_tools(tools: list[Tool]) -> list[dict]:
        return [
            {"name": t.name, "description": t.description, "input_schema": t.input_schema}
            for t in tools
        ]

    def chat(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[Tool],
        max_tokens: int = 1024,
    ) -> Response:
        sys_block = [
            {
                "type": "text",
                "text": system,
                "cache_control": {"type": "ephemeral"},
            }
        ]
        kwargs: dict[str, Any] = dict(
            model=self._model,
            max_tokens=max_tokens,
            system=sys_block,
            messages=self._to_anthropic_messages(messages),
        )
        if tools:
            kwargs["tools"] = self._to_anthropic_tools(tools)
        result = self._client.messages.create(**kwargs)

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in result.content:
            btype = getattr(block, "type", None)
            if btype == "text":
                text_parts.append(block.text)
            elif btype == "tool_use":
                tool_calls.append(
                    ToolCall(id=block.id, name=block.name, args=dict(block.input or {}))
                )
        stop = result.stop_reason
        if stop == "tool_use":
            stop_reason = "tool_use"
        elif stop == "max_tokens":
            stop_reason = "max_tokens"
        else:
            stop_reason = "end_turn"
        return Response(
            text="".join(text_parts),
            tool_calls=tool_calls,
            stop_reason=stop_reason,  # type: ignore[arg-type]
        )
