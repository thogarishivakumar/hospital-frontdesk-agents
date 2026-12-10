"""Unwrap an MCP tool result into the JSON dict the tool meant to return.

MCP wraps a tool's string return in content blocks and in structuredContent, so
a tool that returns {"free": [...]} arrives nested two levels down.
"""

from __future__ import annotations

import json
from typing import Any


def unwrap(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return {"result": payload}
    if isinstance(payload.get("structuredContent"), dict):
        inner = payload["structuredContent"]
        if isinstance(inner.get("result"), str):
            try:
                return json.loads(inner["result"])
            except json.JSONDecodeError:
                pass
        return inner
    if isinstance(payload.get("result"), str):
        try:
            return json.loads(payload["result"])
        except json.JSONDecodeError:
            pass
    blocks = payload.get("content")
    if isinstance(blocks, list) and blocks and isinstance(blocks[0], dict):
        text = blocks[0].get("text")
        if isinstance(text, str):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                pass
    return payload
