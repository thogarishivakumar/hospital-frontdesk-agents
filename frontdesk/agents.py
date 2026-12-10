"""The agent tree: one orchestrator and three specialists.

The orchestrator owns routing and nothing else. Each specialist gets its own
MCP connection to the same clinic server, filtered to the tools that specialist
is allowed to use.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Union

from google.adk.agents import LlmAgent
from google.adk.models import BaseLlm
from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
from mcp import StdioServerParameters

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

ModelFactory = Callable[[str], Union[str, BaseLlm]]

SCHEDULING_TOOLS = ["list_departments", "check_availability", "book_slot"]
RECORDS_TOOLS = ["find_appointments", "reschedule_appointment", "cancel_appointment"]
TRIAGE_TOOLS = ["suggest_department", "list_departments"]

FRONT_DESK_INSTRUCTION = """You are the front desk of a hospital in Hyderabad.
You do not book, cancel, reschedule or triage anything yourself: you have no
clinic tools. Your only job is to send the patient's request to the specialist
who owns it.

- Availability, choosing a slot, booking a new appointment -> scheduling_agent
- Looking up, moving or cancelling an appointment that already exists -> records_agent
- "Which department should I see for these symptoms?" -> triage_agent

Send the whole request in one handover, including the patient's name, phone and
any date they mentioned, so the specialist does not have to ask again. If the
request needs two specialists, hand over to the first one and let it continue.
Never invent a slot, a reference number or a doctor's name.
"""

SCHEDULING_INSTRUCTION = """You book new appointments.
Use check_availability to find open slots, then book_slot with a slot id that
came back from the tool. Never make up a slot id, a date or a doctor.
You need the patient's name and phone before you book; ask for whichever is
missing. After booking, read back the reference, department, doctor, date and
time. If no slot is free on the requested date, offer the nearest open date.
"""

RECORDS_INSTRUCTION = """You look after appointments that already exist.
Use find_appointments with the patient's phone to get the booking reference.
Use reschedule_appointment or cancel_appointment with that reference. Never
guess a reference. Confirm the change with the new date and time, or confirm
that the appointment was cancelled.
"""

TRIAGE_INSTRUCTION = """You answer "which department should I see".
Use suggest_department with the patient's own words. It is a keyword table, not
a diagnosis: report the department it matched and the keyword it matched on.
If the result says urgent, say clearly that this may be an emergency and that
they should call 108 for an ambulance now. If the patient then wants an
appointment, hand over to scheduling_agent with their name and phone.
Never name a condition or a treatment.
"""


def clinic_toolset(db_path: str, tool_filter: list[str]) -> McpToolset:
    """One MCP connection to the clinic server, limited to `tool_filter`."""
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    return McpToolset(
        connection_params=StdioConnectionParams(
            server_params=StdioServerParameters(
                command=sys.executable,
                args=["-m", "frontdesk.server", "--db", os.path.abspath(db_path)],
                env=env,
                cwd=REPO_ROOT,
            )
        ),
        tool_filter=tool_filter,
    )


def build_specialists(db_path: str, model_factory: ModelFactory) -> list[LlmAgent]:
    return [
        LlmAgent(
            name="scheduling_agent",
            model=model_factory("scheduling_agent"),
            description="Checks slot availability and books new appointments.",
            instruction=SCHEDULING_INSTRUCTION,
            tools=[clinic_toolset(db_path, SCHEDULING_TOOLS)],
        ),
        LlmAgent(
            name="records_agent",
            model=model_factory("records_agent"),
            description="Finds, reschedules and cancels existing appointments.",
            instruction=RECORDS_INSTRUCTION,
            tools=[clinic_toolset(db_path, RECORDS_TOOLS)],
        ),
        LlmAgent(
            name="triage_agent",
            model=model_factory("triage_agent"),
            description="Suggests a department for a symptom description.",
            instruction=TRIAGE_INSTRUCTION,
            tools=[clinic_toolset(db_path, TRIAGE_TOOLS)],
        ),
    ]


def build_front_desk(db_path: str, model_factory: ModelFactory) -> LlmAgent:
    return LlmAgent(
        name="front_desk",
        model=model_factory("front_desk"),
        description="Hospital front desk. Routes a request to the right specialist.",
        instruction=FRONT_DESK_INSTRUCTION,
        sub_agents=build_specialists(db_path, model_factory),
    )


def live_model_factory(model_name: str | None = None) -> ModelFactory:
    """Real Gemini models. Needs GOOGLE_API_KEY in the environment."""
    name = model_name or os.environ.get("FRONTDESK_MODEL", "gemini-2.5-flash")
    return lambda _agent_name: name
