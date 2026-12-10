"""Run one patient message through the agent tree."""

from __future__ import annotations

from typing import Any

from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

APP_NAME = "frontdesk"


async def run_message(
    agent: LlmAgent, text: str, user_id: str = "patient-1"
) -> list[Any]:
    """Send one user message and collect every event the run produced."""
    runner = InMemoryRunner(agent=agent, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id=user_id
    )
    message = types.Content(role="user", parts=[types.Part(text=text)])
    events = []
    async for event in runner.run_async(
        user_id=user_id, session_id=session.id, new_message=message
    ):
        events.append(event)
    return events
