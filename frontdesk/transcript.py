"""Turn ADK events into a transcript a reviewer can read."""

from __future__ import annotations

import json
from typing import Any

from .results import unwrap

MAX_RESULT_CHARS = 220


def _shorten(payload: Any) -> str:
    text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return text if len(text) <= MAX_RESULT_CHARS else text[: MAX_RESULT_CHARS - 3] + "..."


def render(events: list[Any], user_text: str | None = None) -> list[str]:
    lines: list[str] = []
    if user_text:
        lines.append(f'patient -> front_desk: "{user_text}"')

    for event in events:
        content = getattr(event, "content", None)
        if content is None or not content.parts:
            continue
        author = getattr(event, "author", "?")
        for part in content.parts:
            if part.function_call is not None:
                call = part.function_call
                if call.name == "transfer_to_agent":
                    target = (call.args or {}).get("agent_name")
                    lines.append(f"[{author}] hands over to {target}")
                else:
                    args = json.dumps(call.args or {}, ensure_ascii=False)
                    lines.append(f"[{author}] calls {call.name}({args})")
            elif part.function_response is not None:
                response = part.function_response
                if response.name == "transfer_to_agent":
                    continue
                lines.append(f"[{author}] <- {_shorten(unwrap(response.response))}")
            elif part.text and part.text.strip():
                lines.append(f"[{author}] says: {part.text.strip()}")

    deduped: list[str] = []
    for line in lines:
        if not deduped or deduped[-1] != line:
            deduped.append(line)
    return deduped
