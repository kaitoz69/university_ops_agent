from agent.db import Database
from agent.tools import action_tool, analysis_tool, information_tool, reporting_tool


def test_information_tool_courses_all():
    result = information_tool.run(category="courses")
    assert result["ok"] is True
    assert any(c["course_id"] == "CSE301" for c in result["data"])


def test_information_tool_courses_filtered():
    result = information_tool.run(category="courses", id="CSE301")
    assert result["ok"] is True
    assert len(result["data"]) == 1
    assert result["data"][0]["name"] == "Software Engineering"


def test_information_tool_not_found():
    result = information_tool.run(category="courses", id="NOPE999")
    assert result["ok"] is False
    assert result["error"]["code"] == "not_found"


def test_information_tool_rooms():
    result = information_tool.run(category="rooms")
    assert result["ok"] is True
    assert any(r["room_id"] == "LEC-101" for r in result["data"])
    assert isinstance(result["data"][0]["equipment"], list)


def test_information_tool_professors():
    result = information_tool.run(category="professors", id="prof-001")
    assert result["ok"] is True
    assert result["data"][0]["name"] == "Dr. Aoude"


def test_information_tool_policies():
    result = information_tool.run(category="policies")
    assert result["ok"] is True
    assert "registration" in result["data"]


def test_information_tool_invalid_category():
    result = information_tool.run(category="bogus")
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_category"


def test_analysis_tool_no_conflict(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    result = analysis_tool.run(
        db, kind="room_booking", resource_id="LEC-101", date="2026-07-10",
        start_time="18:00", end_time="19:00",
    )
    assert result["ok"] is True
    assert result["data"]["has_conflict"] is False
    assert result["data"]["severity"] == "none"


def test_analysis_tool_detects_booking_overlap(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    db.create_booking(kind="room", resource_id="LEC-101", student_name="Sam",
                       start_time="2026-07-10T18:00:00", end_time="2026-07-10T19:00:00")
    result = analysis_tool.run(
        db, kind="room_booking", resource_id="LEC-101", date="2026-07-10",
        start_time="18:30", end_time="19:30",
    )
    assert result["ok"] is True
    assert result["data"]["has_conflict"] is True
    assert result["data"]["severity"] == "blocking"


def test_analysis_tool_detects_class_schedule_conflict(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    # prof-002 teaches CSE301 Monday 09:00-10:30 — booking office hours then should conflict.
    result = analysis_tool.run(
        db, kind="office_hour_booking", resource_id="prof-002", date="2026-07-13",  # a Monday
        start_time="09:30", end_time="10:00",
    )
    assert result["ok"] is True
    assert result["data"]["has_conflict"] is True


def test_analysis_tool_invalid_time_range(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    result = analysis_tool.run(
        db, kind="room_booking", resource_id="LEC-101", date="2026-07-10",
        start_time="10:00", end_time="09:00",
    )
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_input"


def test_action_tool_book_and_cancel(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    booked = action_tool.book_office_hour_or_room(
        db, kind="room", resource_id="LAB-B2", student_name="Sam",
        date="2026-07-10", start_time="18:00", end_time="19:00",
    )
    assert booked["ok"] is True
    booking_id = booked["data"]["booking_id"]

    cancelled = action_tool.cancel_booking(db, booking_id=booking_id)
    assert cancelled["ok"] is True
    assert cancelled["data"]["status"] == "cancelled"


def test_action_tool_rejects_conflicting_booking(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    first = action_tool.book_office_hour_or_room(
        db, kind="room", resource_id="LAB-B2", student_name="Sam",
        date="2026-07-10", start_time="18:00", end_time="19:00",
    )
    assert first["ok"] is True

    second = action_tool.book_office_hour_or_room(
        db, kind="room", resource_id="LAB-B2", student_name="Jordan",
        date="2026-07-10", start_time="18:30", end_time="19:30",
    )
    assert second["ok"] is False
    assert second["error"]["code"] == "schedule_conflict"


def test_reporting_tool_booking_summary(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    action_tool.book_office_hour_or_room(
        db, kind="room", resource_id="LAB-B2", student_name="Sam",
        date="2026-07-10", start_time="18:00", end_time="19:00",
    )
    report = reporting_tool.run(db, report_type="booking_summary")
    assert report["ok"] is True
    assert "Booking Summary" in report["data"]["markdown"]


def test_reporting_tool_weekly_schedule(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    report = reporting_tool.run(db, report_type="weekly_schedule", subject_id="prof-001")
    assert report["ok"] is True
    assert "Dr. Aoude" in report["data"]["markdown"]


def test_reporting_tool_missing_subject_id(tmp_path):
    db = Database(str(tmp_path / "university.db"))
    report = reporting_tool.run(db, report_type="room_utilization")
    assert report["ok"] is False
    assert report["error"]["code"] == "invalid_input"
