from agent.memory import LongTermMemory, ShortTermMemory, WorkingMemory


def test_short_term_memory_rolling_history():
    stm = ShortTermMemory(max_turns=2)
    stm.set_user_name("Alex")
    for i in range(6):
        stm.add("user", f"msg-{i}")
    history = stm.history()
    assert stm.user_name == "Alex"
    assert len(history) == 4  # max_turns=2 -> maxlen=4
    assert history[-1]["content"] == "msg-5"


def test_working_memory_reset_and_as_dict():
    wm = WorkingMemory()
    wm.current_intent = "book_office_hour_or_room"
    wm.collected_fields = {"resource_id": "prof-001"}
    wm.missing_fields = ["date"]
    wm.pending_confirmation = {"tool_name": "x", "arguments": {}}
    wm.workflow_state = "GATHER_INFO"

    as_dict = wm.as_dict()
    assert as_dict["current_intent"] == "book_office_hour_or_room"

    wm.reset_task()
    assert wm.current_intent is None
    assert wm.collected_fields == {}
    assert wm.missing_fields == []
    assert wm.pending_confirmation is None
    assert wm.workflow_state == "IDLE"


def test_long_term_memory_round_trip(tmp_path):
    ltm = LongTermMemory(str(tmp_path), user_id="alex")
    assert ltm.load() == {}
    ltm.update(preferred_professor="prof-001")
    assert ltm.load() == {"preferred_professor": "prof-001"}
    ltm.update(preferred_professor="prof-002", note="prefers afternoons")
    assert ltm.load() == {"preferred_professor": "prof-002", "note": "prefers afternoons"}


def test_long_term_memory_no_user_id_is_noop(tmp_path):
    ltm = LongTermMemory(str(tmp_path), user_id=None)
    assert ltm.load() == {}
    ltm.save({"a": 1})
    assert ltm.load() == {}
