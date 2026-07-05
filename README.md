# AI University Operations Agent

A Dockerized, domain-specific AI agent that acts as a campus operations assistant:
scheduling, room allocation, exam conflict detection, office-hour booking, and grounded
student support — with a dashboard surface aiming for a polished, commercial-SaaS feel
rather than a bare chat box.

## What it does

- Answers grounded questions about courses, room locations, professor office hours, and
  registration/exam policies.
- Checks a proposed booking or exam slot for room/professor/student time conflicts and
  returns a severity-ranked conflict list.
- Books or cancels office-hour and room reservations — only after explicit user
  confirmation, and only if no unresolved conflict exists.
- Generates a weekly schedule, room-utilization summary, or conflict report, exportable
  from the UI.
- Escalates anything out of scope to a simulated human-staff handoff instead of guessing.

## Architecture

```
app.py                 Streamlit UI: Chat tab, Dashboard tab (KPIs, calendar grid, charts),
                        sidebar (Working Memory + Trace + Notifications feed)
agent/orchestrator.py  Explicit state machine: IDLE -> CLASSIFY_INTENT -> GATHER_INFO -> ANALYZE
                        -> CONFIRM_ACTION -> EXECUTE_ACTION -> REPORT -> IDLE, with a FALLBACK branch
agent/llm_client.py    Google Gemini tool-use wrapper (the model proposes actions; the
                        orchestrator, not the model, controls transitions)
agent/memory.py        ShortTermMemory (conversation), WorkingMemory (explicit task state),
                        LongTermMemory (bonus: cross-session preference file per user)
agent/db.py            SQLite schema + CRUD for bookings/exam_schedule/notifications
agent/tools/           4 typed tools: information, analysis, action, reporting
agent/data/            Structured reference data (JSON/CSV/YAML) — no RAG, no vector DB
evaluation/            20+ documented test conversations + scoring script
tests/                 pytest suite using a FakeLLM stub (no API key/network needed)
report/                Technical report
```

## Why no RAG / vector database

Course, room, professor, and policy data is small, static, and structured, so it lives in
JSON/CSV/YAML and is accessed through deterministic, typed tool functions instead of a
retrieval pipeline. RAG would become worth it if the university added a large corpus of
unstructured documents (e.g. full course catalogs, handbooks) that needed semantic search
rather than exact structured lookups.

## Running locally (without Docker)

Requires Python 3.11+ and a Google Gemini API key (free tier available at
[aistudio.google.com/app/apikey](https://aistudio.google.com/app/apikey)).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # then fill in GEMINI_API_KEY
streamlit run app.py
```

Run the offline test suite (no API key required — uses a scripted FakeLLM):

```bash
pytest
```

## Running with Docker (the required evaluator path)

```bash
cp .env.example .env              # fill in GEMINI_API_KEY
docker compose up --build
```

Then open http://localhost:8501. Booking data and logs persist in the `university-data`
named volume across restarts.

## Environment variables

| Variable         | Required | Purpose                                          |
| ----------------- | -------- | ------------------------------------------------- |
| `GEMINI_API_KEY`  | Yes      | Auth for the Gemini reasoning core                |
| `APP_USER_ID`     | No       | Enables cross-session long-term memory (bonus)    |
| `GEMINI_MODEL`    | No       | Overrides the default model (`gemini-2.5-flash`)  |

No secrets are hard-coded anywhere in the codebase; all are read from environment variables
via `.env` (excluded from version control by `.gitignore`).

## Evaluation

```bash
python evaluation/run_eval.py
```

Runs the 20+ scripted conversations in `evaluation/scenarios.yaml` against the live
orchestrator, then writes `evaluation/results/report.md` with task-completion rate,
tool-selection accuracy, fallback accuracy, and the count of unsafe/invalid actions
executed. Requires a real `GEMINI_API_KEY` since it exercises the live model.
