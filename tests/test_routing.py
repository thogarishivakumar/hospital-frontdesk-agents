import json

from frontdesk import scenarios, store
from frontdesk.agents import build_front_desk
from frontdesk.replay import ReplayLlm
from frontdesk.runtime import run_message
from tests.conftest import run


def _build(db_path, plans):
    models = {}

    def factory(agent_name):
        model = ReplayLlm(model="replay", plan=plans.get(agent_name, []))
        models[agent_name] = model
        return model

    return build_front_desk(db_path, factory), models


def _texts(events):
    out = []
    for event in events:
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    out.append(part.text)
    return out


def test_booking_lands_on_the_scheduling_agent(db_path):
    scenario = scenarios.all_scenarios(db_path)[0]
    agent, models = _build(db_path, scenario["plans"])
    events = run(run_message(agent, scenario["user"]))

    authors = [event.author for event in events if event.content]
    assert authors[0] == "front_desk"
    assert "scheduling_agent" in authors
    assert "records_agent" not in authors
    assert any("reference is APT-" in text for text in _texts(events))

    conn = store.connect(db_path)
    booked = conn.execute("SELECT reference, patient_name FROM slots WHERE status='booked'").fetchall()
    conn.close()
    assert len(booked) == 1
    assert booked[0]["patient_name"] == "Ravi Kumar"


def test_orchestrator_has_no_clinic_tools(db_path):
    scenario = scenarios.all_scenarios(db_path)[0]
    agent, models = _build(db_path, scenario["plans"])
    run(run_message(agent, scenario["user"]))
    assert models["front_desk"].seen_tools[0] == ["transfer_to_agent"]


def test_specialists_only_see_their_own_tools(db_path):
    scenario = scenarios.all_scenarios(db_path)[0]
    agent, models = _build(db_path, scenario["plans"])
    run(run_message(agent, scenario["user"]))
    scheduling = set(models["scheduling_agent"].seen_tools[0])
    assert {"check_availability", "book_slot"} <= scheduling
    assert "find_appointments" not in scheduling
    assert "cancel_appointment" not in scheduling


def test_reschedule_moves_the_appointment(db_path):
    booking, reschedule = scenarios.all_scenarios(db_path)[:2]
    agent, _ = _build(db_path, booking["plans"])
    run(run_message(agent, booking["user"]))

    agent, _ = _build(db_path, reschedule["plans"])
    events = run(run_message(agent, reschedule["user"]))
    assert any("Moved APT-" in text for text in _texts(events))

    conn = store.connect(db_path)
    row = conn.execute("SELECT date, reference FROM slots WHERE status='booked'").fetchone()
    conn.close()
    assert row["date"] != store.open_dates(db_path, "Cardiology")[0]
