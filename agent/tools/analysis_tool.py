"""Analysis tool: detects room/office-hour booking conflicts, exam-room conflicts, and
clashes against a professor's regular class schedule."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

from ..db import Database
from . import information_tool

SCHEMA = {
    "name": "check_schedule_conflict",
    "description": (
        "Check whether a proposed room booking, office-hour booking, or exam slot "
        "conflicts with existing bookings, exams, or a professor's class schedule. "
        "Always call this before booking a room/office hour or adding an exam slot."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {
                "type": "string",
                "enum": ["room_booking", "office_hour_booking", "exam_slot"],
            },
            "resource_id": {
                "type": "string",
                "description": "room_id for room_booking/exam_slot, or professor_id for office_hour_booking.",
            },
            "date": {"type": "string", "description": "ISO date, e.g. '2026-07-10'."},
            "start_time": {"type": "string", "description": "24h time, e.g. '14:00'."},
            "end_time": {"type": "string", "description": "24h time, e.g. '14:30'."},
        },
        "required": ["kind", "resource_id", "date", "start_time", "end_time"],
    },
}


def run(db: Database, kind: str, resource_id: str, date: str, start_time: str, end_time: str) -> Dict[str, Any]:
    """Input schema: see SCHEMA. Output schema:
    {ok, data: {has_conflict: bool, severity: none|blocking, conflicts: [str]}, error?}.
    """
    try:
        start_dt = datetime.strptime(f"{date} {start_time}", "%Y-%m-%d %H:%M")
        end_dt = datetime.strptime(f"{date} {end_time}", "%Y-%m-%d %H:%M")
    except ValueError as exc:
        return {"ok": False, "data": None, "error": {"code": "invalid_input", "message": f"Bad date/time: {exc}"}}

    if end_dt <= start_dt:
        return {
            "ok": False,
            "data": None,
            "error": {"code": "invalid_input", "message": "end_time must be after start_time."},
        }

    conflicts: List[str] = []
    start_iso = f"{date}T{start_time}:00"
    end_iso = f"{date}T{end_time}:00"

    if kind in ("room_booking", "office_hour_booking"):
        for b in db.find_overlapping_bookings(resource_id, start_iso, end_iso):
            conflicts.append(
                f"Existing {b['kind']} booking #{b['id']} for {b['student_name']} "
                f"from {b['start_time']} to {b['end_time']}."
            )

    if kind == "exam_slot":
        for e in db.find_overlapping_exams(resource_id, date, start_time, end_time):
            conflicts.append(
                f"Existing exam for {e['course_id']} in room {e['room_id']} "
                f"from {e['start_time']} to {e['end_time']} on {e['date']}."
            )

    if kind == "office_hour_booking":
        weekday = start_dt.strftime("%A")
        courses_result = information_tool.run(category="courses")
        if courses_result["ok"]:
            for course in courses_result["data"]:
                if course["instructor_id"] != resource_id:
                    continue
                for meeting in course["meeting_times"]:
                    if meeting["day"] != weekday:
                        continue
                    m_start = datetime.strptime(meeting["start"], "%H:%M").time()
                    m_end = datetime.strptime(meeting["end"], "%H:%M").time()
                    if not (end_dt.time() <= m_start or start_dt.time() >= m_end):
                        conflicts.append(
                            f"Professor teaches {course['course_id']} in {course['room_id']} "
                            f"from {meeting['start']} to {meeting['end']} on {weekday}s."
                        )

    return {
        "ok": True,
        "data": {
            "has_conflict": bool(conflicts),
            "severity": "blocking" if conflicts else "none",
            "conflicts": conflicts,
        },
        "error": None,
    }
