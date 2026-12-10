"""MCP server for the clinic.

Every clinic capability the agents can use lives here, behind the Model
Context Protocol, and is reached over stdio. The agents never import this
module; they see the tools as MCP tool definitions.

Run it on its own to check it starts:

    python -m frontdesk.server --db clinic.db
"""

from __future__ import annotations

import argparse
import json
from typing import Any

from mcp.server.mcpserver import MCPServer

from . import store, triage


def _dumps(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False)


def build_server(db_path: str) -> MCPServer:
    """Build the MCP server bound to one SQLite database file."""
    mcp = MCPServer(
        name="clinic-scheduling",
        version="0.1.0",
        instructions=(
            "Clinic front desk tools: department directory, slot availability, "
            "booking, reschedule, cancel, and a keyword-based department suggestion."
        ),
    )

    @mcp.tool()
    def list_departments() -> str:
        """List departments with the doctor, room and OPD hours."""
        conn = store.connect(db_path)
        try:
            return _dumps({"departments": store.departments(conn)})
        finally:
            conn.close()

    @mcp.tool()
    def check_availability(department: str, date: str = "") -> str:
        """List open appointment slots for a department.

        Args:
            department: Department name, e.g. "Cardiology".
            date: Date as YYYY-MM-DD. Leave empty to list every open date.
        """
        conn = store.connect(db_path)
        try:
            slots = store.open_slots(conn, department=department, date=date or None)
            return _dumps(
                {"department": department, "date": date or "any", "free": slots}
            )
        finally:
            conn.close()

    @mcp.tool()
    def book_slot(slot_id: str, patient_name: str, patient_phone: str) -> str:
        """Book one open slot for a patient and return the booking reference.

        Args:
            slot_id: Slot id from check_availability.
            patient_name: Patient's name.
            patient_phone: Patient's phone, digits only if possible.
        """
        phone = "".join(ch for ch in patient_phone if ch.isdigit())
        conn = store.connect(db_path)
        try:
            return _dumps(store.book(conn, slot_id, patient_name, phone))
        finally:
            conn.close()

    @mcp.tool()
    def find_appointments(patient_phone: str) -> str:
        """Find booked appointments for a phone number."""
        phone = "".join(ch for ch in patient_phone if ch.isdigit())
        conn = store.connect(db_path)
        try:
            return _dumps({"patient_phone": phone, "appointments": store.appointments_for(conn, phone)})
        finally:
            conn.close()

    @mcp.tool()
    def reschedule_appointment(reference: str, earliest_date: str = "") -> str:
        """Move an appointment to the earliest open slot in the same department.

        Args:
            reference: Booking reference, e.g. "APT-4F2A".
            earliest_date: Do not move it earlier than this date (YYYY-MM-DD).
        """
        conn = store.connect(db_path)
        try:
            return _dumps(store.reschedule(conn, reference, earliest_date or None))
        finally:
            conn.close()

    @mcp.tool()
    def cancel_appointment(reference: str) -> str:
        """Cancel a booked appointment and free the slot."""
        conn = store.connect(db_path)
        try:
            return _dumps(store.cancel(conn, reference))
        finally:
            conn.close()

    @mcp.tool()
    def suggest_department(symptoms: str) -> str:
        """Map a symptom description to a department using a fixed keyword table.

        Not a diagnosis. Returns the department, the keyword that matched, and
        whether the description contains an emergency marker.
        """
        return _dumps(triage.suggest(symptoms))

    return mcp


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Clinic MCP server (stdio).")
    parser.add_argument("--db", default=store.DEFAULT_DB, help="SQLite database path")
    parser.add_argument(
        "--init-only",
        action="store_true",
        help="Create and seed the database, then exit instead of serving",
    )
    args = parser.parse_args(argv)
    store.init_db(args.db)
    if args.init_only:
        print(args.db)
        return
    build_server(args.db).run(transport="stdio")


if __name__ == "__main__":
    main()
