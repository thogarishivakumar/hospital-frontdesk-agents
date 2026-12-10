"""A replay model: a scripted stand-in for an LLM, for offline runs.

ADK's LlmAgent takes any BaseLlm, so the same agent tree, the same MCP server
and the same Runner can run with a model that replays a fixed plan instead of
calling Gemini. That is what makes the demo and the tests run with no API key.

It is not a language model. It shows the wiring: who hands work to whom, which
tool is called with which arguments, and what the agent says afterwards. The
arguments for a booking are read out of the tool result that came back, so the
script still has to react to real tool output.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Callable, Union

from google.adk.models import BaseLlm, LlmResponse
from google.genai import types

from .results import unwrap


@dataclass
class Say:
    """Speak. The text may be a function of the tool results seen so far."""

    text: Union[str, Callable[[list[dict[str, Any]]], str]]


@dataclass
class Call:
    """Call a tool (or transfer_to_agent) in the same turn as some text.

    Args and `say` may depend on earlier results. `say` exists because an agent
    that only speaks ends its turn: to speak and then hand over, both parts have
    to be in one model response, which is what a real model does too.
    """

    name: str
    args: Union[dict[str, Any], Callable[[list[dict[str, Any]]], dict[str, Any]]] = field(
        default_factory=dict
    )
    say: Union[str, Callable[[list[dict[str, Any]]], str], None] = None


def _tool_results(contents: list[types.Content]) -> list[dict[str, Any]]:
    """Parse the function responses already in this conversation, oldest first."""
    results: list[dict[str, Any]] = []
    for content in contents:
        for part in content.parts or []:
            if part.function_response is None:
                continue
            results.append(unwrap(part.function_response.response))
    return results


class ReplayLlm(BaseLlm):
    """Replays a plan of Say/Call steps, one step per model turn."""

    model: str = "replay"
    plan: list[Any] = []
    turn: int = 0
    seen_tools: list[list[str]] = []

    async def generate_content_async(
        self, llm_request, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        self.seen_tools.append(sorted(llm_request.tools_dict))
        results = _tool_results(llm_request.contents)
        step = self.plan[min(self.turn, len(self.plan) - 1)]
        self.turn += 1

        parts: list[types.Part] = []
        if isinstance(step, Call):
            if step.say is not None:
                parts.append(
                    types.Part(
                        text=step.say(results) if callable(step.say) else step.say
                    )
                )
            args = step.args(results) if callable(step.args) else dict(step.args)
            parts.append(
                types.Part(function_call=types.FunctionCall(name=step.name, args=args))
            )
        else:
            parts.append(
                types.Part(
                    text=step.text(results) if callable(step.text) else step.text
                )
            )
        yield LlmResponse(content=types.Content(role="model", parts=parts))


def first_slot(results: list[dict[str, Any]]) -> str:
    """Pull the first slot id out of the most recent availability result."""
    for payload in reversed(results):
        free = payload.get("free")
        if isinstance(free, list) and free:
            return free[0]["slot_id"]
    raise RuntimeError("no availability result to pick a slot from")


def latest(results: list[dict[str, Any]], key: str) -> Any:
    """Most recent value for `key` across the tool results seen so far."""
    for payload in reversed(results):
        if isinstance(payload, dict) and key in payload:
            return payload[key]
    raise RuntimeError(f"no tool result carried {key!r}")


def latest_payload(results: list[dict[str, Any]], *keys: str) -> dict[str, Any]:
    """Most recent whole tool result that carries all of `keys`."""
    for payload in reversed(results):
        if isinstance(payload, dict) and all(key in payload for key in keys):
            return payload
    raise RuntimeError(f"no tool result carried {keys!r}")
