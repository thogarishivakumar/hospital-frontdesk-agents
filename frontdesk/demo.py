"""Run the front desk offline and print the transcript.

    python -m frontdesk.demo                 # replay model, no API key
    python -m frontdesk.demo --live          # Gemini, needs GOOGLE_API_KEY
    python -m frontdesk.demo --db /tmp/x.db  # use a throwaway database
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import tempfile
import warnings

from . import scenarios, store
from .agents import build_front_desk, live_model_factory
from .replay import ReplayLlm
from .runtime import run_message
from .transcript import render

RULE = "-" * 72


def _replay_factory(plans: dict[str, list]):
    return lambda agent_name: ReplayLlm(model="replay", plan=plans.get(agent_name, []))


def _print_header(db_path: str, live: bool) -> None:
    print(RULE)
    print("Hospital front desk: ADK orchestrator + specialists, clinic tools over MCP")
    if live:
        print(f"Model: {os.environ.get('FRONTDESK_MODEL', 'gemini-2.5-flash')} (live)")
    else:
        print("Model: replay (scripted, no API key). The wiring is real; the model is not.")
    print(f"Database: {db_path}")
    print(RULE)


async def _run(db_path: str, live: bool) -> None:
    store.init_db(db_path)
    scenario_list = scenarios.all_scenarios(db_path)

    for index, scenario in enumerate(scenario_list, start=1):
        if live:
            model_factory = live_model_factory()
        else:
            model_factory = _replay_factory(scenario["plans"])
        agent = build_front_desk(db_path, model_factory)
        events = await run_message(agent, scenario["user"])
        print()
        print(f"Scenario {index}: {scenario['title']}")
        print(RULE)
        for line in render(events, scenario["user"]):
            print(line)
    print()
    print(RULE)
    print("Clinic state after the run:")
    conn = store.connect(db_path)
    for row in conn.execute(
        "SELECT reference, department, doctor, date, time, patient_name FROM slots"
        " WHERE status='booked' ORDER BY date, time"
    ):
        print(
            f"  {row['reference']}  {row['department']:<13} {row['doctor']:<10}"
            f" {row['date']} {row['time']}  {row['patient_name']}"
        )
    conn.close()
    print(RULE)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run the hospital front desk demo.")
    parser.add_argument("--live", action="store_true", help="Use Gemini instead of the replay model")
    parser.add_argument("--db", default="", help="SQLite database path (default: a temp file)")
    args = parser.parse_args(argv)

    warnings.filterwarnings("ignore")
    # The replay model has no token counts, so ADK logs that it skipped usage
    # metadata. Nothing to act on; keep the transcript readable.
    logging.getLogger("google_adk").setLevel(logging.ERROR)
    db_path = args.db or os.path.join(tempfile.mkdtemp(prefix="frontdesk-"), "clinic.db")
    _print_header(db_path, args.live)
    asyncio.run(_run(db_path, args.live))


if __name__ == "__main__":
    main()
