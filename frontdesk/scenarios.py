"""The four conversations the offline demo replays.

Each scenario is a plan per agent. Dates and slot ids are not typed in by hand:
they come from the clinic database and from the tool results the run produces,
so the replay still has to react to what the tools actually returned.
"""

from __future__ import annotations

from typing import Any

from . import store
from .replay import Call, Say, first_slot, latest, latest_payload


def _last_booking(results: list[dict[str, Any]]) -> dict[str, Any]:
    for payload in reversed(results):
        if isinstance(payload, dict) and payload.get("reference"):
            return payload
    raise RuntimeError("no booking result to report on")


def _booking(db_path: str) -> dict[str, Any]:
    day = store.next_open_date(db_path, "Cardiology")
    return {
        "title": "Book a cardiology appointment",
        "user": "I need to see a heart doctor this week. Ravi Kumar, 98765 43210.",
        "plans": {
            "front_desk": [Call("transfer_to_agent", {"agent_name": "scheduling_agent"})],
            "scheduling_agent": [
                Call("check_availability", {"department": "Cardiology", "date": day}),
                Call(
                    "book_slot",
                    lambda results: {
                        "slot_id": first_slot(results),
                        "patient_name": "Ravi Kumar",
                        "patient_phone": "98765 43210",
                    },
                ),
                Say(
                    lambda results: (
                        "Booked with {doctor} on {date} at {time}. "
                        "Your reference is {reference}.".format(**_last_booking(results))
                    )
                ),
            ],
        },
    }


def _reschedule(db_path: str) -> dict[str, Any]:
    later = store.open_dates(db_path, "Cardiology")[-1]
    return {
        "title": "Move an existing appointment",
        "user": "I need to move my appointment later in the week. My number is 98765 43210.",
        "plans": {
            "front_desk": [Call("transfer_to_agent", {"agent_name": "records_agent"})],
            "records_agent": [
                Call("find_appointments", {"patient_phone": "98765 43210"}),
                Call(
                    "reschedule_appointment",
                    lambda results: {
                        "reference": latest(results, "appointments")[0]["reference"],
                        "earliest_date": later,
                    },
                ),
                Say(
                    lambda results: (
                        "Moved {reference} from {old} to {new} at {time}.".format(
                            reference=latest(results, "reference"),
                            old=latest(results, "from")["date"],
                            new=latest(results, "to")["date"],
                            time=latest(results, "to")["time"],
                        )
                    )
                ),
            ],
        },
    }


def _triage_then_book(db_path: str) -> dict[str, Any]:
    day = store.next_open_date(db_path, "Cardiology")
    symptoms = "My father gets breathless and feels tightness in the chest when he climbs stairs."
    return {
        "title": "Which department, then book it",
        "user": f"{symptoms} Can we see someone this week? Name is Sita Devi, 91234 56780.",
        "plans": {
            "front_desk": [Call("transfer_to_agent", {"agent_name": "triage_agent"})],
            "triage_agent": [
                Call("suggest_department", {"symptoms": symptoms}),
                Call(
                    "transfer_to_agent",
                    {"agent_name": "scheduling_agent"},
                    say=lambda results: (
                        "The keyword table matches {department} (on '{matched_on}'). "
                        "This is not a diagnosis; the doctor will assess. "
                        "Passing you to scheduling."
                    ).format(**latest_payload(results, "department", "matched_on")),
                ),
            ],
            "scheduling_agent": [
                Call("check_availability", {"department": "Cardiology", "date": day}),
                Call(
                    "book_slot",
                    lambda results: {
                        "slot_id": first_slot(results),
                        "patient_name": "Sita Devi",
                        "patient_phone": "91234 56780",
                    },
                ),
                Say(
                    lambda results: (
                        "Booked with {doctor} on {date} at {time}. "
                        "Your reference is {reference}.".format(**_last_booking(results))
                    )
                ),
            ],
        },
    }


def _emergency() -> dict[str, Any]:
    symptoms = "My father has crushing chest pain at rest and cannot breathe."
    return {
        "title": "Emergency marker stops the booking",
        "user": symptoms,
        "plans": {
            "front_desk": [Call("transfer_to_agent", {"agent_name": "triage_agent"})],
            "triage_agent": [
                Call("suggest_department", {"symptoms": symptoms}),
                Say(
                    "That reads as an emergency to the clinic's keyword table. "
                    "Call 108 for an ambulance now. I am not booking an appointment "
                    "for this."
                ),
            ],
        },
    }


def all_scenarios(db_path: str) -> list[dict[str, Any]]:
    return [
        _booking(db_path),
        _reschedule(db_path),
        _triage_then_book(db_path),
        _emergency(),
    ]
