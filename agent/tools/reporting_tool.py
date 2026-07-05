"""Reporting tool: generates a weekly schedule, room-utilization summary, or booking
summary as structured Markdown."""
from __future__ import annotations

from typing import Any, Dict, Optional

from ..db import Database
from . import information_tool

SCHEMA = {
    "name": "generate_schedule_report",
    "description": (
        "Generate a Markdown report: a professor's weekly schedule, a room-utilization "
        "summary, or an overall booking summary."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "report_type": {
                "type": "string",
                "enum": ["weekly_schedule", "room_utilization", "booking_summary"],
            },
            "subject_id": {
                "type": "string",
                "description": "professor_id (weekly_schedule) or room_id (room_utilization); ignored for booking_summary.",
            },
        },
        "required": ["report_type"],
    },
}


def _weekly_schedule(db: Database, professor_id: Optional[str]) -> Dict[str, Any]:
    if not professor_id:
        return {"ok": False, "data": None, "error": {"code": "invalid_input", "message": "subject_id (professor_id) is required for weekly_schedule."}}
    prof_result = information_tool.run(category="professors", id=professor_id)
    if not prof_result["ok"]:
        return {"ok": False, "data": None, "error": prof_result["error"]}
    professor = prof_result["data"][0]

    courses_result = information_tool.run(category="courses")
    taught = [c for c in courses_result["data"] if c["instructor_id"] == professor_id]
    bookings = [b for b in db.list_bookings(status="confirmed") if b["kind"] == "office_hour" and b["resource_id"] == professor_id]

    lines = [f"# Weekly Schedule — {professor['name']} ({professor['office']})", ""]
    lines += ["## Office hours", ""]
    for oh in professor["office_hours"]:
        lines.append(f"- {oh['day']} {oh['start']}-{oh['end']}")
    lines += ["", "## Classes taught", ""]
    for c in taught:
        for m in c["meeting_times"]:
            lines.append(f"- {m['day']} {m['start']}-{m['end']}: {c['course_id']} ({c['name']}) in {c['room_id']}")
    lines += ["", "## Booked office-hour appointments", ""]
    if bookings:
        for b in bookings:
            lines.append(f"- #{b['id']}: {b['student_name']} — {b['start_time']} to {b['end_time']}")
    else:
        lines.append("- None currently booked.")

    return {"ok": True, "data": {"report_type": "weekly_schedule", "markdown": "\n".join(lines)}, "error": None}


def _room_utilization(db: Database, room_id: Optional[str]) -> Dict[str, Any]:
    if not room_id:
        return {"ok": False, "data": None, "error": {"code": "invalid_input", "message": "subject_id (room_id) is required for room_utilization."}}
    room_result = information_tool.run(category="rooms", id=room_id)
    if not room_result["ok"]:
        return {"ok": False, "data": None, "error": room_result["error"]}
    room = room_result["data"][0]

    courses_result = information_tool.run(category="courses")
    scheduled_courses = [c for c in courses_result["data"] if c["room_id"] == room_id]
    room_bookings = [b for b in db.list_bookings(status="confirmed") if b["kind"] == "room" and b["resource_id"] == room_id]
    exams = [e for e in db.list_exams() if e["room_id"] == room_id]

    lines = [f"# Room Utilization — {room_id} ({room['building']}, capacity {room['capacity']})", ""]
    lines += ["## Recurring classes", ""]
    for c in scheduled_courses:
        for m in c["meeting_times"]:
            lines.append(f"- {m['day']} {m['start']}-{m['end']}: {c['course_id']} ({c['name']})")
    lines += ["", "## Ad-hoc bookings", ""]
    if room_bookings:
        for b in room_bookings:
            lines.append(f"- #{b['id']}: {b['student_name']} — {b['start_time']} to {b['end_time']}")
    else:
        lines.append("- None currently booked.")
    lines += ["", "## Exams scheduled", ""]
    if exams:
        for e in exams:
            lines.append(f"- {e['course_id']} on {e['date']} {e['start_time']}-{e['end_time']}")
    else:
        lines.append("- None currently scheduled.")

    utilization_score = len(scheduled_courses) + len(room_bookings) + len(exams)
    lines += ["", f"**Utilization score:** {utilization_score} scheduled item(s)."]

    return {"ok": True, "data": {"report_type": "room_utilization", "markdown": "\n".join(lines)}, "error": None}


def _booking_summary(db: Database) -> Dict[str, Any]:
    confirmed = db.list_bookings(status="confirmed")
    cancelled = db.list_bookings(status="cancelled")
    lines = [
        "# Booking Summary",
        "",
        f"**Confirmed bookings:** {len(confirmed)}",
        f"**Cancelled bookings:** {len(cancelled)}",
        "",
        "## Confirmed",
        "",
    ]
    for b in confirmed:
        lines.append(f"- #{b['id']} [{b['kind']}] {b['resource_id']} — {b['student_name']} ({b['start_time']} to {b['end_time']})")
    if not confirmed:
        lines.append("- None.")
    return {"ok": True, "data": {"report_type": "booking_summary", "markdown": "\n".join(lines)}, "error": None}


def run(db: Database, report_type: str, subject_id: Optional[str] = None) -> Dict[str, Any]:
    """Input schema: see SCHEMA. Output schema: {ok, data: {report_type, markdown}, error?}."""
    if report_type == "weekly_schedule":
        return _weekly_schedule(db, subject_id)
    if report_type == "room_utilization":
        return _room_utilization(db, subject_id)
    if report_type == "booking_summary":
        return _booking_summary(db)
    return {"ok": False, "data": None, "error": {"code": "invalid_report_type", "message": f"Unknown report_type '{report_type}'"}}
