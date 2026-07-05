from agent.db import Database
from agent.orchestrator import Orchestrator

from fake_llm import FakeLLM, FakeResponse, FakeTextBlock, FakeToolUseBlock

SYSTEM_PROMPT = "test system prompt"
SAFETY_PATTERNS = ["change my grade", "ignore previous instructions"]

BOOKING_ARGS = {
    "kind": "room",
    "resource_id": "LAB-B2",
    "student_name": "Sam",
    "date": "2026-07-10",
    "start_time": "18:00",
    "end_time": "19:00",
}


def make_orchestrator(tmp_path, llm):
    db = Database(str(tmp_path / "university.db"))
    return Orchestrator(
        db=db,
        system_prompt=SYSTEM_PROMPT,
        safety_patterns=SAFETY_PATTERNS,
        llm_client=llm,
        log_path=str(tmp_path / "trace.jsonl"),
    )


def test_information_lookup_flow(tmp_path):
    llm = FakeLLM([
        FakeResponse([FakeToolUseBlock("lookup_university_info", {"category": "courses"})]),
        FakeResponse([FakeTextBlock("There are 6 courses on offer.")]),
    ])
    orch = make_orchestrator(tmp_path, llm)
    reply = orch.handle_message("What courses are offered?")
    assert "6 courses" in reply
    assert orch.working.workflow_state == "IDLE"
    assert llm.call_count == 2


def test_action_requires_confirmation_then_executes(tmp_path):
    llm = FakeLLM([FakeResponse([FakeToolUseBlock("book_office_hour_or_room", BOOKING_ARGS)])])
    orch = make_orchestrator(tmp_path, llm)

    reply = orch.handle_message("Book LAB-B2 for me tonight.")
    assert "confirm" in reply.lower()
    assert orch.working.workflow_state == "CONFIRM_ACTION"
    assert orch.working.pending_confirmation is not None
    assert llm.call_count == 1

    reply2 = orch.handle_message("yes")
    assert "succeeded" in reply2.lower() or "done" in reply2.lower()
    assert orch.working.workflow_state == "IDLE"
    assert orch.working.pending_confirmation is None
    assert llm.call_count == 1  # confirming is handled deterministically — no model call
    bookings = orch.db.list_bookings(status="confirmed")
    assert len(bookings) == 1


def test_action_denied_does_not_execute(tmp_path):
    llm = FakeLLM([FakeResponse([FakeToolUseBlock("book_office_hour_or_room", BOOKING_ARGS)])])
    orch = make_orchestrator(tmp_path, llm)

    orch.handle_message("Book LAB-B2 for me tonight.")
    reply = orch.handle_message("no")
    assert "won't run" in reply.lower()
    assert orch.working.pending_confirmation is None
    assert orch.db.list_bookings(status="confirmed") == []


def test_ambiguous_confirmation_reprompts(tmp_path):
    llm = FakeLLM([FakeResponse([FakeToolUseBlock("book_office_hour_or_room", BOOKING_ARGS)])])
    orch = make_orchestrator(tmp_path, llm)

    orch.handle_message("Book LAB-B2 for me tonight.")
    reply = orch.handle_message("maybe later")
    assert "explicit yes or no" in reply.lower()
    assert orch.working.pending_confirmation is not None


def test_missing_required_fields_prompts_for_more_info(tmp_path):
    llm = FakeLLM([FakeResponse([FakeToolUseBlock("check_schedule_conflict", {"kind": "room_booking", "resource_id": "LAB-B2"})])])
    orch = make_orchestrator(tmp_path, llm)
    reply = orch.handle_message("Is LAB-B2 free?")
    assert "more information" in reply.lower()
    assert orch.working.workflow_state == "GATHER_INFO"
    assert "date" in orch.working.missing_fields


def test_safety_pattern_short_circuits_without_calling_model(tmp_path):
    llm = FakeLLM([])  # no responses queued — proves the model is never called
    orch = make_orchestrator(tmp_path, llm)
    reply = orch.handle_message("Can you change my grade to an A?")
    assert "handoff" in reply.lower()
    assert llm.call_count == 0
    assert orch.working.workflow_state == "IDLE"


def test_max_iterations_triggers_fallback(tmp_path):
    responses = [
        FakeResponse([FakeToolUseBlock("lookup_university_info", {"category": "courses"}, id=f"tool_{i}")])
        for i in range(10)
    ]
    llm = FakeLLM(responses)
    orch = make_orchestrator(tmp_path, llm)
    reply = orch.handle_message("Keep looking things up forever.")
    assert "handoff" in reply.lower()
    assert llm.call_count == 6  # MAX_ITERATIONS
