# Hospital front desk on ADK, with clinic tools over MCP

A front-desk agent that takes a patient's request and hands it to one of three
specialists: scheduling, records, and triage. Every clinic capability the
specialists use lives in a separate MCP server and is reached over stdio, so
the agents never import clinic code and never hold a database connection.

Built on Google's Agent Development Kit (`google-adk==2.11.0`) and the official
MCP Python SDK (`mcp==2.3.0`). Runs on Python 3.10+.

```
                        patient message
                              |
                       +------+------+
                       |  front_desk |          routing only, no clinic tools
                       +------+------+
                              | transfer_to_agent
        +---------------------+---------------------+
        |                     |                     |
+-------+--------+   +--------+-------+   +---------+------+
| scheduling_agent|  | records_agent  |   | triage_agent   |
+-------+--------+   +--------+-------+   +---------+------+
        |  MCP (stdio)        |  MCP (stdio)        |  MCP (stdio)
        |  check_availability |  find_appointments  |  suggest_department
        |  book_slot          |  reschedule         |  list_departments
        |                     |  cancel             |
        +---------------------+---------------------+
                              |
                 +------------+------------+
                 |  clinic MCP server      |   7 tools, SQLite behind them
                 |  frontdesk/server.py    |
                 +-------------------------+
```

## Why this exists

I built a [Telugu hospital appointment voice agent](https://github.com/thogarishivakumar/telugu-hospital-voice-agent) earlier: one
agent, a set of plain Python functions, Google Sheets as the booking store. It works, and the
whole thing sits in one file, which is fine until a second channel needs the
same booking logic or a second agent needs to reuse it.

This is the back office split out of that agent. The tools moved behind MCP,
the single agent became an orchestrator plus three specialists, and the booking
store became SQLite so the whole thing can run on a laptop with no cloud
account.

## Run it

Three commands, about two minutes, no API key:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m frontdesk.demo      # prints four conversations
.venv/bin/python -m pytest -q           # 9 tests, ~4 seconds
```

`python -m frontdesk.inspect_mcp` shows the tools as an MCP client sees them,
with their input schemas, and calls one:

```
7 tools exposed over MCP:

  check_availability
    List open appointment slots for a department.
    input: {"department": {"title": "Department", "type": "string"}, "date": {"default": "", "title": "Date", "type": "string"}}
...
call_tool('check_availability', {'department': 'Cardiology'}):
  {"department": "Cardiology", "date": "any", "free": [{"slot_id": "2026-12-11T09:30-cardiology", ...}]}
```

### What the demo prints

Four conversations, each a fresh session against a throwaway database:

1. Book a cardiology appointment.
2. Move that appointment later in the week.
3. "My father gets breathless..." then triage, then a booking.
4. An emergency marker: triage refuses to book and says call 108.

Real output, trimmed:

```
Scenario 1: Book a cardiology appointment
------------------------------------------------------------------------
patient -> front_desk: "I need to see a heart doctor this week. Ravi Kumar, 98765 43210."
[front_desk] hands over to scheduling_agent
[scheduling_agent] calls check_availability({"department": "Cardiology", "date": "2026-12-11"})
[scheduling_agent] <- {"department": "Cardiology", "date": "2026-12-11", "free": [{"slot_id": "2026-12-11T09:30-cardiology", ...
[scheduling_agent] calls book_slot({"slot_id": "2026-12-11T09:30-cardiology", "patient_name": "Ravi Kumar", "patient_phone": "98765 43210"})
[scheduling_agent] <- {"ok": true, "reference": "APT-8C84", "department": "Cardiology", "doctor": "Dr. Rao", ...}
[scheduling_agent] says: Booked with Dr. Rao on 2026-12-11 at 09:30. Your reference is APT-8C84.

Scenario 3: Which department, then book it
------------------------------------------------------------------------
[front_desk] hands over to triage_agent
[triage_agent] calls suggest_department({"symptoms": "My father gets breathless and feels tightness in the chest when he climbs stairs."})
[triage_agent] <- {"department": "Cardiology", "matched_on": "breathless", "urgent": false, "advice": null}
[triage_agent] says: The keyword table matches Cardiology (on 'breathless'). This is not a diagnosis; the doctor will assess. Passing you to scheduling.
[triage_agent] hands over to scheduling_agent
[scheduling_agent] calls check_availability({"department": "Cardiology", "date": "2026-12-11"})
...
```

## The model in the demo is a replay, and that is deliberate

`frontdesk/replay.py` is a `BaseLlm` subclass that replays a fixed plan of
`Call` and `Say` steps. ADK's `LlmAgent` takes any `BaseLlm`, so the same agent
tree, the same MCP server and the same runner run with a model that costs
nothing and returns the same thing every time.

What it proves: the orchestrator hands over to the right specialist, each
specialist sees only its own tools, the MCP server is really doing the work,
and the booking lands in the database. What it does not prove: that a real
model would choose the same tool, write the same sentence, or ask the right
follow-up question. Booking arguments are read out of the tool result that came
back (`first_slot`, `latest`), so the script does have to react to real output,
but the plan itself is mine, not the model's.

`python -m frontdesk.demo --live` swaps in Gemini (`FRONTDESK_MODEL`, default
`gemini-2.5-flash`) with `GOOGLE_API_KEY` set. That path is wired and untested:
I built this without a key, so I have not recorded a live run. Treat the replay
transcript as evidence about the wiring, not about the agent's judgement.

## Design decisions

**Tools behind MCP, not plain functions.** A `@tool`-decorated Python function
is faster to write. MCP buys two things: the clinic capability becomes its own
process with its own published schema, so the voice agent, an ADK web UI and
any other MCP client can use the same server; and what an agent is allowed to
do becomes configuration (`tool_filter`) instead of a code change. It costs a
subprocess per specialist and a layer of nesting to debug, since a tool result
arrives wrapped in content blocks and `structuredContent`.

**One MCP connection per specialist, filtered.** `scheduling_agent` cannot see
`cancel_appointment`; `records_agent` cannot see `book_slot`; `front_desk` has
no clinic tool at all, only `transfer_to_agent`. A shared toolset with every
tool would be cheaper and would let a routing mistake cancel an appointment.
`tests/test_routing.py` asserts what each agent's model actually saw.

**The orchestrator only routes.** Its instruction is about handing over, and it
has nothing to hand over with. If routing goes wrong the failure is "wrong
department", not "wrong appointment cancelled". It costs one extra model hop
per request, and the front desk cannot answer a trivial question on its own.

**Triage is a keyword table, not a model judgement.** `frontdesk/triage.py`
maps a fixed list of phrases to a department and flags emergency markers. Which
department to send a patient to is a policy decision; a table can be read,
tested and audited, and a wrong answer is a wrong answer rather than a
hallucination. The cost is real: it matches "chest pain" inside "no chest
pain", it misses paraphrases, and it only speaks English. The agent is told to
report the department and the keyword it matched, and never to name a
condition.

**SQLite with data seeded relative to today.** The demo has to run with no
setup, and slots seeded to a fixed date go stale. Seeding is relative to the
current date, five working days out. Booking is a single conditional `UPDATE`
so two racing processes cannot both take a slot, but SQLite is still a
single-writer store, not a production booking system.

## Tests

`python -m pytest -q`, 9 tests, about four seconds, no network:

- `test_triage.py`: keyword mapping, emergency flag, and that unknown symptoms
  do not invent a department.
- `test_server_tools.py`: connects to the MCP server over stdio, asserts the
  seven tool names, and books the same slot twice to prove the second attempt
  is refused.
- `test_routing.py`: runs the booking and reschedule conversations end to end
  and asserts the author of each event, that the booking is in the database,
  that `front_desk` saw only `transfer_to_agent`, and that
  `scheduling_agent` did not see the records tools.

## What is not built

- No recorded live Gemini run. `--live` is wired, not verified.
- The replay model is a script: it does not measure prompt quality, tool-choice
  accuracy or anything a real model would get wrong.
- The MCP server has no authentication and speaks stdio to a local process. Put
  it on HTTP and it needs auth and a per-patient scope before it touches real
  data.
- Triage is English keywords only, with no negation handling. The voice agent
  is Telugu; this is not.
- No conversation persistence across restarts (`InMemoryRunner`), no retry
  policy, no audit log of who booked what.
- No CI configuration, no packaging, no deployment. The tests run locally.

## Layout

```
frontdesk/
  store.py       SQLite schema, seeding, booking, reschedule, cancel
  triage.py      keyword table: symptoms -> department, emergency markers
  server.py      MCP server, 7 tools, stdio transport
  agents.py      orchestrator + three specialists, per-agent MCP toolsets
  replay.py      BaseLlm that replays a plan (offline model)
  scenarios.py   the four demo conversations, as plans per agent
  runtime.py     one message in, events out
  transcript.py  events -> readable lines
  demo.py        python -m frontdesk.demo
  inspect_mcp.py python -m frontdesk.inspect_mcp
tests/
```

## Related

- [telugu-hospital-voice-agent](https://github.com/thogarishivakumar/telugu-hospital-voice-agent): the voice front door. One agent, plain
  function tools, Google Sheets as the booking store.
- [hospital-referral-a2a](https://github.com/thogarishivakumar/hospital-referral-a2a): two hospital agents finding a specialist
  slot across the A2A protocol, with no shared database.

All patient data in this repository is invented.
