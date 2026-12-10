"""Keyword mapping from a symptom description to a department.

This is a lookup table, not a diagnosis. It exists so the agent has a
deterministic, testable rule for "which department" instead of asking the model
to invent one. Anything that looks urgent is flagged and the patient is told to
call an ambulance rather than book.
"""

from __future__ import annotations

from typing import Any

RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "Cardiology",
        (
            "chest pain",
            "chest tightness",
            "palpitation",
            "breathless",
            "breathlessness",
            "shortness of breath",
            "blood pressure",
            "swollen legs",
        ),
    ),
    (
        "Orthopaedics",
        (
            "knee",
            "back pain",
            "fracture",
            "joint",
            "sprain",
            "shoulder",
            "hip pain",
            "ankle",
        ),
    ),
    (
        "Paediatrics",
        (
            "my child",
            "my son",
            "my daughter",
            "infant",
            "baby",
            "toddler",
        ),
    ),
]

URGENT_MARKERS = (
    "crushing",
    "at rest",
    "fainted",
    "unconscious",
    "cannot breathe",
    "can't breathe",
    "severe bleeding",
    "bleeding heavily",
)

EMERGENCY_ADVICE = (
    "If this is happening now, call 108 for an ambulance instead of booking an appointment."
)


def suggest(text: str) -> dict[str, Any]:
    lowered = text.lower()
    department = None
    matched_on = None
    for name, keywords in RULES:
        for keyword in keywords:
            if keyword in lowered:
                department = name
                matched_on = keyword
                break
        if department:
            break
    urgent = [marker for marker in URGENT_MARKERS if marker in lowered]
    result: dict[str, Any] = {
        "department": department,
        "matched_on": matched_on,
        "urgent": bool(urgent),
        "advice": EMERGENCY_ADVICE if urgent else None,
    }
    if department is None:
        result["note"] = "no keyword matched; ask the patient which department or doctor they want"
    return result
