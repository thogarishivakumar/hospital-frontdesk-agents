import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from frontdesk.agents import REPO_ROOT
from tests.conftest import run

EXPECTED_TOOLS = {
    "list_departments",
    "check_availability",
    "book_slot",
    "find_appointments",
    "reschedule_appointment",
    "cancel_appointment",
    "suggest_department",
}


def _params(db_path):
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "frontdesk.server", "--db", db_path],
        env=env,
        cwd=REPO_ROOT,
    )


async def _exercise(db_path):
    async with stdio_client(_params(db_path)) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            availability = await session.call_tool(
                "check_availability", {"department": "Cardiology"}
            )
            return names, availability.content[0].text


def test_server_lists_expected_tools(db_path):
    names, _ = run(_exercise(db_path))
    assert names == EXPECTED_TOOLS


async def _book_twice(db_path):
    async with stdio_client(_params(db_path)) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            free = await session.call_tool("check_availability", {"department": "Orthopaedics"})
            slot_id = json.loads(free.content[0].text)["free"][0]["slot_id"]
            first = await session.call_tool(
                "book_slot",
                {"slot_id": slot_id, "patient_name": "Anita", "patient_phone": "90000 00001"},
            )
            second = await session.call_tool(
                "book_slot",
                {"slot_id": slot_id, "patient_name": "Bala", "patient_phone": "90000 00002"},
            )
            return json.loads(first.content[0].text), json.loads(second.content[0].text)


def test_a_slot_cannot_be_booked_twice(db_path):
    first, second = run(_book_twice(db_path))
    assert first["ok"] is True
    assert first["reference"].startswith("APT-")
    assert second["ok"] is False
