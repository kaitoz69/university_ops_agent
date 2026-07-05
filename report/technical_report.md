# Technical Report — AI University Operations Agent

## 1. Problem and scope

The AI University Operations Agent is a campus assistant that answers grounded questions
about courses, rooms, and professors; detects room/office-hour/exam scheduling conflicts;
books and cancels office-hour or room reservations (with confirmation); and generates
schedule/utilization reports. It aims to feel like a small, polished operations product —
dashboards, a weekly calendar view, and booking analytics — rather than a bare chat box,
while staying grounded in structured data and explicit workflow control throughout.

## 2. System architecture

| Layer | Implementation |
| --- | --- |
| Chat interface | Streamlit (`app.py`) — Chat tab, Dashboard tab, sidebar |
| Orchestration | `agent/orchestrator.py` — explicit state machine (see §3) |
| LLM reasoning core | `agent/llm_client.py` — Google Gemini, tool-use enabled |
| Tool layer | `agent/tools/` — information, analysis, action (x2), reporting |
| Memory layer | `agent/memory.py` — short-term, working, optional long-term |
| Data layer | `agent/data/` (JSON/CSV/YAML) + SQLite (`agent/db.py`) |
| Container layer | `Dockerfile` + `compose.yaml` — single Streamlit service |

## 3. Workflow and control

States: `IDLE → CLASSIFY_INTENT → GATHER_INFO → ANALYZE → CONFIRM_ACTION → EXECUTE_ACTION
→ REPORT → IDLE`, with a parallel `FALLBACK` branch. The LLM proposes a tool call or a
final answer via Gemini's function-calling API; `Orchestrator` — not the model — decides
what actually happens:

- **Argument validation**: every tool call's arguments are checked against the tool's
  `input_schema["required"]` list before execution; missing fields route to `GATHER_INFO`
  and ask the user for the specific missing values.
- **Confirmation gate**: tools flagged `requires_confirmation=True` (`book_office_hour_or_room`,
  `cancel_booking`) are never executed on the model's say-so. The orchestrator stores the
  proposed call in working memory's `pending_confirmation` and requires an explicit
  "yes"/"no" from the user, classified by a **deterministic keyword matcher**
  (`_classify_confirmation`), not by asking the model to interpret the reply — a
  false-positive confirmation on a state-changing action was judged unacceptable to leave
  to model judgment.
- **Iteration cap**: `MAX_ITERATIONS = 6` bounds the model+tool loop per user turn; if
  exceeded, the orchestrator forces a deterministic fallback rather than looping forever.
- **Deterministic safety short-circuit**: known out-of-scope/misuse phrases (grade changes,
  exam-answer requests, prompt-injection patterns like "ignore previous instructions") are
  matched *before* the model is even called, guaranteeing these cases are handled the same
  way every time regardless of model behavior.
- **Logging**: every intent classification, tool call (with arguments and result), error,
  state transition, and fallback is appended as one JSON line to `logs/trace.jsonl` via
  `agent/logging_config.py`, and surfaced live in the UI sidebar.

## 4. Tools

| Tool | Category | Confirmation | Purpose |
| --- | --- | --- | --- |
| `lookup_university_info` | Information | No | Grounded course/room/professor/policy facts |
| `check_schedule_conflict` | Analysis | No | Detects room/office-hour/exam overlaps and class-schedule clashes |
| `book_office_hour_or_room` | Action | Yes | Creates a booking; rejects it if a conflict exists |
| `cancel_booking` | Action | Yes | Cancels a confirmed booking; rejects if already cancelled |
| `generate_schedule_report` | Reporting | No | Weekly schedule, room-utilization, or booking-summary Markdown report |

Each tool returns a structured `{ok, data, error}` result rather than raising, so failures
are surfaced to the user (and the model) without ever fabricating a successful outcome.

## 5. Memory

- **Short-term** (mandatory): rolling conversation history + the user's name, scoped to
  the Streamlit session.
- **Working** (mandatory): an explicit dataclass mirroring the brief's required fields —
  `current_intent`, `collected_fields`, `missing_fields`, `pending_confirmation`,
  `latest_tool_result`, `workflow_state` — rendered live in the sidebar.
- **Long-term** (bonus): a per-user JSON preference file under `data/long_term/`, keyed by
  `APP_USER_ID` or the entered name, for cross-session preferences (e.g. a preferred
  professor or room).

## 6. Why no RAG / vector database

Course, room, professor, and policy data is small, static, and structured. It is stored as
JSON/CSV/YAML and read through deterministic, typed tool functions instead of a retrieval
pipeline. RAG would become worth it if the university added a large corpus of unstructured
documents (e.g. full course catalogs, student handbooks) that needed semantic search rather
than exact structured lookups.

## 7. Framework, model, and infrastructure choices

- **Orchestration**: a plain custom Python state machine rather than LangGraph/CrewAI —
  chosen so every team member can read and explain the entire control flow line-by-line
  for the individual-understanding requirement, without an external framework's internals
  standing between the code and the explanation.
- **Model**: Google Gemini (`gemini-2.5-flash` by default, overridable via `GEMINI_MODEL`)
  via the official `google-genai` Python SDK's function-calling API. Chosen over Anthropic
  Claude / OpenAI for this project specifically because of its free API tier, which removes
  the billing barrier for a course assignment. `agent/llm_client.py` exposes a small
  provider-agnostic `complete(system, messages, tools)` interface, so swapping to a
  different backend later only requires rewriting that one file.
- **Interface**: Streamlit, chosen specifically because its `st.dataframe`/`st.bar_chart`/
  `st.metric` primitives make a genuinely useful dashboard achievable without a separate
  frontend stack.
- **Data/persistence**: stdlib `sqlite3` (no ORM) for mutable booking/exam/notification
  records; JSON/CSV/YAML for static reference data.
- **Container**: single-service Docker image (`python:3.12-slim`), non-root user, named
  volume for `data/`+`logs/`, health check against Streamlit's `/_stcore/health`.

## 8. Evaluation

`evaluation/scenarios.yaml` defines 22 scripted conversations spanning every category in
the brief's minimum evaluation suite (grounded questions, valid/invalid analysis inputs,
successful/rejected actions, memory across turns, missing/ambiguous info, unsupported
requests, duplicate/conflicting actions, prompt/tool misuse). `evaluation/run_eval.py`
replays each against the live orchestrator and writes `evaluation/results/report.md` with
task-completion rate, tool-selection accuracy, fallback accuracy, and the count of unsafe
actions executed. *(Run `python evaluation/run_eval.py` with a real `GEMINI_API_KEY`
and paste the resulting metrics here before submission.)*

In addition, `tests/` contains a fully offline `pytest` suite (tool logic, memory, and the
full orchestrator state machine driven by a scripted `FakeLLM`) that requires no API key
and verifies the deterministic control logic described in §3.

## 9. Limitations

- There is no student-course enrollment data source, so exam-conflict detection operates
  at the room/time level (two exams can't share a room and overlapping times) rather than
  per-student; this is documented rather than silently assumed away.
- The deterministic safety-pattern list is a fixed set of substrings; it will not catch
  every rephrasing of an out-of-scope or adversarial request, though it does guarantee
  consistent handling of the cases it does match.
- Long-term memory is a simple per-file JSON store, adequate for a course project but not
  for concurrent multi-instance deployment.

## 10. Use of AI development tools

This project was built with assistance from **Claude Code** (Anthropic), an AI coding
assistant, which was used to scaffold the project structure, generate the domain data,
tools, orchestrator, Streamlit UI, tests, Docker configuration, and this report, under
direction and review from the student team. This is separate from the *runtime* LLM the
finished application calls at conversation time, which is Google Gemini (§7) — the coding
assistant used to build the project and the model embedded in the shipped product are two
different things and are declared separately here for clarity.

## 11. Team contributions

| Student | Role | Contribution |
| --- | --- | --- |
| _TBD_ | Tools Engineer | Typed tools, validation, domain data, database schema |
| _TBD_ | Agent Engineer | Workflow, routing, prompts, stopping rules, fallback logic |
| _TBD_ | Platform & Interface | Memory/state, web interface, Docker packaging, trace logging, tests, demo |

*(Fill in names and specifics before submission — all three students should be able to
explain the complete system, per the brief.)*
