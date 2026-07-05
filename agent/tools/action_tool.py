"""Action tools: book and cancel office-hour/room reservations. Both are state-changing
and are flagged requires_confirmation=True so the orchestrator gates them behind explicit
user confirmation before they execute."""
from __future__ import annotations

from typing import Any, Dict

from ..db import Database
from . import analysis_tool

BOOK_SCHEMA = {
    "name": "book_office_hour_or_room",
    "description": (
        "Book an office-hour slot with a professor or reserve a room for a time window. "
        "Rejects the booking if a conflict exists. This is a state-changing action and "
        "requires explicit user confirmation before it is executed."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": ["office_hour", "room"]},
            "resource_id": {
                "type": "string",
                "description": "professor_id for office_hour, room_id for room.",
            },
            "student_name": {"type": "string"},
            "date": {"type": "string", "description": "ISO date, e.g. '2026-07-10'."},
            "start_time": {"type": "string", "description": "24h time, e.g. '14:00'."},
            "end_time": {"type": "string", "description": "24h time, e.g. '14:30'."},
        },
        "required": ["kind", "resource_id", "student_name", "date", "start_time", "end_time"],
    },
    "requires_confirmation": True,
}

CANCEL_SCHEMA = {
    "name": "cancel_booking",
    "description": "Cancel an existing confirmed booking by id. Requires explicit user confirmation.",
    "input_schema": {
        "type": "object",
        "properties": {"booking_id": {"type": "integer"}},
        "required": ["booking_id"],
    },
    "requires_confirmation": True,
}


def book_office_hour_or_room(
    db: Database, kind: str, resource_id: str, student_name: str, date: str, start_time: str, end_time: str
) -> Dict[str, Any]:
    """Input schema: see BOOK_SCHEMA. Output schema: {ok, data: {booking_id, status}, error?}."""
    analysis_kind = "office_hour_booking" if kind == "office_hour" else "room_booking"
    conflict_result = analysis_tool.run(
        db, kind=analysis_kind, resource_id=resource_id, date=date, start_time=start_time, end_time=end_time
    )
    if not conflict_result["ok"]:
        return {"ok": False, "data": None, "error": conflict_result["error"]}
    if conflict_result["data"]["has_conflict"]:
        return {
            "ok": False,
            "data": conflict_result["data"],
            "error": {
                "code": "schedule_conflict",
                "message": "Booking rejected: conflicts with an existing booking or class schedule.",
            },
        }

    start_iso = f"{date}T{start_time}:00"
    end_iso = f"{date}T{end_time}:00"
    booking_id = db.create_booking(
        kind=kind, resource_id=resource_id, student_name=student_name, start_time=start_iso, end_time=end_iso
    )
    db.add_notification(
        student_name,
        f"Booking #{booking_id} confirmed: {kind} with {resource_id} on {date} {start_time}-{end_time}.",
    )
    return {"ok": True, "data": {"booking_id": booking_id, "status": "confirmed"}, "error": None}


def cancel_booking(db: Database, booking_id: int) -> Dict[str, Any]:
    """Input schema: see CANCEL_SCHEMA. Output schema: {ok, data: booking_row, error?}."""
    booking = db.get_booking(booking_id)
    if booking is None:
        return {"ok": False, "data": None, "error": {"code": "not_found", "message": f"No booking #{booking_id}."}}
    if booking["status"] != "confirmed":
        return {
            "ok": False,
            "data": booking,
            "error": {"code": "invalid_state", "message": f"Booking #{booking_id} is already '{booking['status']}'."},
        }
    updated = db.cancel_booking(booking_id)
    db.add_notification(booking["student_name"], f"Booking #{booking_id} cancelled.")
    return {"ok": True, "data": updated, "error": None}
