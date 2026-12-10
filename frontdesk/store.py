"""SQLite clinic store shared by the MCP server and the tests.

Deliberately boring: two tables, plain SQL, no ORM. The point of this repo is
the agent and MCP layer, so the data layer stays small enough to read in one
sitting.
"""

from __future__ import annotations

import datetime as dt
import os
import secrets
import sqlite3
from typing import Any

DEFAULT_DB = os.environ.get("CLINIC_DB", "clinic.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS departments (
  name TEXT PRIMARY KEY,
  doctor TEXT NOT NULL,
  room TEXT NOT NULL,
  opd_hours TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS slots (
  slot_id TEXT PRIMARY KEY,
  department TEXT NOT NULL,
  doctor TEXT NOT NULL,
  date TEXT NOT NULL,
  time TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  patient_name TEXT,
  patient_phone TEXT,
  reference TEXT
);
"""

DEPARTMENTS = [
    ("Cardiology", "Dr. Rao", "Block A, 2nd floor", "09:00-13:00"),
    ("Orthopaedics", "Dr. Menon", "Block B, 1st floor", "10:00-14:00"),
    ("Paediatrics", "Dr. Iyer", "Block A, ground floor", "09:30-13:30"),
]

SLOT_TIMES = ("09:30", "11:00", "12:15")


def connect(db_path: str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _weekdays(start: dt.date, count: int) -> list[dt.date]:
    days: list[dt.date] = []
    day = start
    while len(days) < count:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    return days


def init_db(db_path: str = DEFAULT_DB, start: dt.date | None = None) -> str:
    """Create the schema and seed open slots the first time a database is made.

    Slots are seeded relative to today so the demo never runs against last
    year's calendar. Five working days, three slots a day, three departments.
    """
    start = start or dt.date.today() + dt.timedelta(days=1)
    conn = connect(db_path)
    try:
        with conn:
            conn.executescript(SCHEMA)
            if conn.execute("SELECT COUNT(*) FROM slots").fetchone()[0] == 0:
                conn.executemany(
                    "INSERT OR IGNORE INTO departments VALUES (?,?,?,?)", DEPARTMENTS
                )
                rows = []
                for day in _weekdays(start, 5):
                    for name, doctor, _, _ in DEPARTMENTS:
                        for slot_time in SLOT_TIMES:
                            rows.append(
                                (
                                    f"{day.isoformat()}T{slot_time}-{name.lower()}",
                                    name,
                                    doctor,
                                    day.isoformat(),
                                    slot_time,
                                )
                            )
                conn.executemany(
                    "INSERT INTO slots (slot_id, department, doctor, date, time)"
                    " VALUES (?,?,?,?,?)",
                    rows,
                )
    finally:
        conn.close()
    return db_path


def open_slots(
    conn: sqlite3.Connection, department: str | None = None, date: str | None = None
) -> list[dict[str, Any]]:
    sql = "SELECT slot_id, department, doctor, date, time FROM slots WHERE status='open'"
    args: list[Any] = []
    if department:
        sql += " AND lower(department)=lower(?)"
        args.append(department)
    if date:
        sql += " AND date=?"
        args.append(date)
    sql += " ORDER BY date, time"
    return [dict(row) for row in conn.execute(sql, args)]


def next_open_date(db_path: str, department: str) -> str | None:
    conn = connect(db_path)
    try:
        row = conn.execute(
            "SELECT MIN(date) FROM slots WHERE status='open' AND lower(department)=lower(?)",
            (department,),
        ).fetchone()
    finally:
        conn.close()
    return row[0] if row and row[0] else None


def open_dates(db_path: str, department: str) -> list[str]:
    conn = connect(db_path)
    try:
        rows = conn.execute(
            "SELECT DISTINCT date FROM slots WHERE status='open' AND lower(department)=lower(?)"
            " ORDER BY date",
            (department,),
        ).fetchall()
    finally:
        conn.close()
    return [row[0] for row in rows]


def book(
    conn: sqlite3.Connection, slot_id: str, patient_name: str, patient_phone: str
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM slots WHERE slot_id=?", (slot_id,)).fetchone()
    if row is None:
        return {"ok": False, "reason": f"no slot with id {slot_id}"}
    if row["status"] != "open":
        return {"ok": False, "reason": f"slot {slot_id} is already booked"}
    reference = "APT-" + secrets.token_hex(2).upper()
    with conn:
        # The status check is in the UPDATE, not just in the SELECT above, so two
        # processes racing for the same slot cannot both win.
        cursor = conn.execute(
            "UPDATE slots SET status='booked', patient_name=?, patient_phone=?,"
            " reference=? WHERE slot_id=? AND status='open'",
            (patient_name, patient_phone, reference, slot_id),
        )
    if cursor.rowcount != 1:
        return {"ok": False, "reason": f"slot {slot_id} was taken while booking"}
    return {
        "ok": True,
        "reference": reference,
        "department": row["department"],
        "doctor": row["doctor"],
        "date": row["date"],
        "time": row["time"],
        "patient_name": patient_name,
    }


def appointments_for(conn: sqlite3.Connection, phone: str) -> list[dict[str, Any]]:
    digits = "".join(ch for ch in phone if ch.isdigit())
    rows = conn.execute(
        "SELECT reference, department, doctor, date, time, patient_name, patient_phone"
        " FROM slots WHERE status='booked' AND patient_phone=? ORDER BY date, time",
        (digits,),
    ).fetchall()
    return [dict(row) for row in rows]


def _appointment_by_reference(
    conn: sqlite3.Connection, reference: str
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM slots WHERE reference=? AND status='booked'", (reference.upper(),)
    ).fetchone()


def reschedule(
    conn: sqlite3.Connection, reference: str, earliest_date: str | None = None
) -> dict[str, Any]:
    """Move an appointment to the earliest open slot in the same department."""
    row = _appointment_by_reference(conn, reference)
    if row is None:
        return {"ok": False, "reason": f"no booked appointment with reference {reference}"}
    sql = "SELECT * FROM slots WHERE status='open' AND department=? AND date>=?"
    args: list[Any] = [row["department"], earliest_date or row["date"]]
    sql += " ORDER BY date, time LIMIT 1"
    target = conn.execute(sql, args).fetchone()
    if target is None:
        return {
            "ok": False,
            "reason": f"no open {row['department']} slot on or after {earliest_date or row['date']}",
        }
    with conn:
        conn.execute(
            "UPDATE slots SET status='open', patient_name=NULL, patient_phone=NULL,"
            " reference=NULL WHERE slot_id=?",
            (row["slot_id"],),
        )
        cursor = conn.execute(
            "UPDATE slots SET status='booked', patient_name=?, patient_phone=?,"
            " reference=? WHERE slot_id=? AND status='open'",
            (row["patient_name"], row["patient_phone"], row["reference"], target["slot_id"]),
        )
        if cursor.rowcount != 1:
            raise sqlite3.IntegrityError(f"slot {target['slot_id']} was taken while rescheduling")
    return {
        "ok": True,
        "reference": row["reference"],
        "from": {"date": row["date"], "time": row["time"]},
        "to": {"date": target["date"], "time": target["time"], "doctor": target["doctor"]},
    }


def cancel(conn: sqlite3.Connection, reference: str) -> dict[str, Any]:
    row = _appointment_by_reference(conn, reference)
    if row is None:
        return {"ok": False, "reason": f"no booked appointment with reference {reference}"}
    with conn:
        conn.execute(
            "UPDATE slots SET status='open', patient_name=NULL, patient_phone=NULL,"
            " reference=NULL WHERE slot_id=?",
            (row["slot_id"],),
        )
    return {
        "ok": True,
        "reference": row["reference"],
        "cancelled": {"department": row["department"], "date": row["date"], "time": row["time"]},
    }


def departments(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute("SELECT * FROM departments ORDER BY name")]
