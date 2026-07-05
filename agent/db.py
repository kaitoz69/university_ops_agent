"""SQLite persistence for the university operations agent (stdlib sqlite3, no ORM)."""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional

DB_PATH_DEFAULT = "data/university.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'office_hour' or 'room'
    resource_id TEXT NOT NULL,        -- professor_id or room_id
    student_name TEXT NOT NULL,
    start_time TEXT NOT NULL,         -- ISO 8601
    end_time TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exam_schedule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_id TEXT NOT NULL,
    room_id TEXT NOT NULL,
    date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, path: str = DB_PATH_DEFAULT):
        self.path = path
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    # ---- bookings ----

    def create_booking(
        self, kind: str, resource_id: str, student_name: str, start_time: str, end_time: str
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                """INSERT INTO bookings (kind, resource_id, student_name, start_time, end_time, status, created_at)
                   VALUES (?, ?, ?, ?, ?, 'confirmed', ?)""",
                (kind, resource_id, student_name, start_time, end_time, now_iso()),
            )
            return cur.lastrowid

    def get_booking(self, booking_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM bookings WHERE id = ?", (booking_id,)).fetchone()
            return dict(row) if row else None

    def cancel_booking(self, booking_id: int) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            conn.execute(
                "UPDATE bookings SET status = 'cancelled' WHERE id = ? AND status = 'confirmed'", (booking_id,)
            )
        return self.get_booking(booking_id)

    def find_overlapping_bookings(self, resource_id: str, start_time: str, end_time: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM bookings
                   WHERE resource_id = ? AND status = 'confirmed'
                     AND NOT (end_time <= ? OR start_time >= ?)""",
                (resource_id, start_time, end_time),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_bookings(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM bookings WHERE status = ? ORDER BY id DESC", (status,)
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM bookings ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    # ---- exam schedule ----

    def list_exams(self, course_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if course_id:
                rows = conn.execute("SELECT * FROM exam_schedule WHERE course_id = ?", (course_id,)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM exam_schedule ORDER BY date, start_time").fetchall()
            return [dict(r) for r in rows]

    def find_overlapping_exams(
        self, room_id: str, date: str, start_time: str, end_time: str
    ) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM exam_schedule
                   WHERE room_id = ? AND date = ?
                     AND NOT (end_time <= ? OR start_time >= ?)""",
                (room_id, date, start_time, end_time),
            ).fetchall()
            return [dict(r) for r in rows]

    def seed_exam(self, course_id: str, room_id: str, date: str, start_time: str, end_time: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO exam_schedule (course_id, room_id, date, start_time, end_time) VALUES (?, ?, ?, ?, ?)",
                (course_id, room_id, date, start_time, end_time),
            )
            return cur.lastrowid

    # ---- notifications ----

    def add_notification(self, user: str, message: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notifications (user, message, created_at, read) VALUES (?, ?, ?, 0)",
                (user, message, now_iso()),
            )
            return cur.lastrowid

    def list_notifications(self, user: Optional[str] = None, unread_only: bool = False) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            query = "SELECT * FROM notifications WHERE 1=1"
            params: List[Any] = []
            if user:
                query += " AND user = ?"
                params.append(user)
            if unread_only:
                query += " AND read = 0"
            query += " ORDER BY id DESC"
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def mark_notifications_read(self, user: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE notifications SET read = 1 WHERE user = ?", (user,))
