# Explainer: hospital front desk on ADK + MCP

Notes on what this repo is, why it is built this way, and what I say when
someone asks about it. Nothing here claims more than the code does.

## What it does, in four sentences

A patient's message goes to a `front_desk` agent that has no clinic tools and
one job: hand the request to a specialist. Three specialists cover new
bookings, existing appointments, and "which department should I see". Their
tools are not Python functions inside the agent; they are seven tools published
by a separate MCP server over stdio, and each specialist connects to it with a
filter that hides the tools it should not use. The booking store is SQLite, so
the whole thing runs offline in about four seconds with `python -m frontdesk.demo`.

## Four decisions, and why

**1. The tools are an MCP server, not plain functions.** A decorated function
is one line and no process. MCP is worth it because the tool surface becomes a
real boundary: its own process, its own published schema, usable by any MCP
client. That means the same clinic server can serve the voice agent, a web UI
and this demo, and the agents' permissions become config (`tool_filter`) rather
than code. The cost is real: three subprocesses, and tool results arrive nested
inside MCP content blocks, which is why `results.py` exists.

**2. The orchestrator cannot do the work.** `front_desk` sees exactly one tool,
`transfer_to_agent`. If routing is wrong, the worst case is "sent to the wrong
department", not "cancelled the wrong appointment". The cost is one extra model
call per request, and the front desk cannot answer a simple question itself.

**3. Each specialist gets its own filtered connection.** Least privilege, and
it is testable: `test_routing.py` asserts what each agent's model actually saw,
not what I intended. One shared toolset would be cheaper and would put
`cancel_appointment` in front of the agent that books.

**4. Triage is a keyword table, not a model.** Mapping "breathless" to
Cardiology is a policy decision. A table can be read by a doctor, tested, and
audited, and it fails the same way twice. The model is told to report the
department and the keyword it matched, never a condition. The honest weakness:
it matches inside negations ("no chest pain"), misses paraphrases, and is
English only.

## Questions I expect, and the answer I would give

**"Is this actually multi-agent, or one agent with a switch?"**
Three real `LlmAgent` instances in a `sub_agents` tree, and control moves by
`transfer_to_agent`, which ADK executes as a tool call. Each specialist has its
own instruction, its own model instance and its own MCP connection. Scenario 3
shows a hop between two specialists: triage speaks and hands to scheduling in
the same turn.

**"Why does an agent speak and hand over in one turn?"**
Because an agent that only speaks ends its turn. The transfer has to be in the
same model response as the text, which is what a real model does and what the
`Call(..., say=...)` step reproduces. I hit that as a bug first: the transfer
was in the next step of my script and never ran.

**"How do you know the routing works if the model is scripted?"**
I do not know that a real model routes well. I know the wiring is correct: the
transfer is executed by ADK, the right specialist runs, the MCP tool is called
with real arguments, and the row lands in SQLite. The tests assert the wiring.
Model quality is the part the replay cannot tell you, and `--live` is the flag
that would show it.

**"What breaks if two patients book the same slot at once?"**
The `UPDATE` that marks a slot booked carries `AND status='open'`, so the
second writer updates zero rows and gets "slot was taken while booking" instead
of a double booking. `test_server_tools.py` covers the sequential version of
that. What is not handled: retry, queueing, or a real reservation hold. SQLite
is a single-writer store, not a booking system.

**"Why not let one agent have all seven tools and skip the orchestrator?"**
Fewer moving parts, and for a two-tool clinic I would. At seven tools with
booking, cancellation and triage mixed together, the failure modes stop being
symmetric: a routing mistake is recoverable, a wrong cancellation is not. The
split also makes each instruction short enough to actually read.

**"What does ADK give you that a loop over the OpenAI API would not?"**
Session and event plumbing, agent transfer as a first-class concept, tool
schemas generated from MCP, and a model interface (`BaseLlm`) that let me swap
in a replay model for tests. What it costs: an opinionated event model, and a
debugging surface where a failure can be in your agent, in ADK, or in the MCP
transport.

**"Where would this fall over in production?"**
MCP over stdio with no auth, so any process that can spawn it can book
appointments. No conversation persistence, no retry on a failed tool call, no
audit trail of who booked what, and a keyword triage that would need a clinician
to own it before it went near a patient. I would move the server to HTTP with
per-patient scoped auth, put Postgres behind it with a real reservation step,
and add an audit table, in that order.

**"What was the hardest part?"**
The MCP result shape. A tool that returns a JSON string comes back inside
`content` blocks and `structuredContent`, so the first version of the replay
model could not find the slot id it had just been given. Unwrapping that once,
in `results.py`, fixed both the demo and the transcript.
