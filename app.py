"""Streamlit UI: Chat tab + Dashboard tab (KPIs, calendar grid, charts) + sidebar
(Working Memory + Trace log + Notifications feed)."""
from __future__ import annotations

import os
import uuid
from datetime import datetime

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from agent.db import Database
from agent.memory import LongTermMemory
from agent.orchestrator import Orchestrator
from agent.prompts import SAFETY_PATTERNS, SYSTEM_PROMPT
from agent.tools import information_tool

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

st.set_page_config(page_title="AI University Operations Agent", page_icon="🎓", layout="wide")
DB_PATH = os.path.join(PROJECT_ROOT, "data", "university.db")
LONG_TERM_DIR = os.path.join(PROJECT_ROOT, "data", "long_term")
LOG_PATH = os.path.join(PROJECT_ROOT, "logs", "trace.jsonl")


@st.cache_resource
def get_db() -> Database:
    return Database(DB_PATH)


def get_orchestrator(user_id: str) -> Orchestrator:
    if "orchestrator" not in st.session_state:
        db = get_db()
        long_term = LongTermMemory(LONG_TERM_DIR, user_id)
        st.session_state["orchestrator"] = Orchestrator(
            db=db,
            system_prompt=SYSTEM_PROMPT,
            safety_patterns=SAFETY_PATTERNS,
            session_id=str(uuid.uuid4()),
            long_term_memory=long_term,
            log_path=LOG_PATH,
        )
    return st.session_state["orchestrator"]


def render_sidebar(orch: Orchestrator) -> None:
    st.sidebar.header("Working Memory")
    st.sidebar.json(orch.working.as_dict())

    st.sidebar.header("Notifications")
    notifications = get_db().list_notifications(user=orch.short_term.user_name) if orch.short_term.user_name else []
    if notifications:
        for n in notifications[:10]:
            st.sidebar.caption(f"🔔 {n['message']}")
    else:
        st.sidebar.caption("No notifications yet.")

    st.sidebar.header("Trace Log (latest)")
    events = orch.tracer.recent(limit=15)
    if events:
        for e in reversed(events):
            label = e.get("reason") or e.get("tool_name") or e.get("to_state") or ""
            st.sidebar.caption(f"`{e['event_type']}` — {label}")
    else:
        st.sidebar.caption("No events logged yet.")

    if not os.environ.get("GEMINI_API_KEY"):
        st.sidebar.warning("GEMINI_API_KEY is not set — copy .env.example to .env and add your key.")


def render_chat_tab(orch: Orchestrator) -> None:
    for msg in orch.short_term.history():
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    prompt = st.chat_input("Ask about courses, rooms, office hours, or make a booking...")
    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    reply = orch.handle_message(prompt)
                except Exception as exc:  # noqa: BLE001 — surface the error, never crash the UI
                    reply = f"Something went wrong: {exc}"
            st.markdown(reply)
        st.rerun()


def render_dashboard_tab() -> None:
    db = get_db()
    confirmed = db.list_bookings(status="confirmed")
    cancelled = db.list_bookings(status="cancelled")
    notifications = db.list_notifications()

    st.subheader("Key Metrics")
    k1, k2, k3 = st.columns(3)
    k1.metric("Confirmed Bookings", len(confirmed))
    k2.metric("Cancelled Bookings", len(cancelled))
    k3.metric("Notifications Sent", len(notifications))

    st.subheader("Courses")
    courses = information_tool.run(category="courses")["data"]
    st.dataframe(pd.DataFrame(courses), width="stretch")

    st.subheader("Rooms")
    rooms = information_tool.run(category="rooms")["data"]
    st.dataframe(pd.DataFrame(rooms), width="stretch")

    st.subheader("Weekly Calendar — Select a Room or Professor")
    professors = information_tool.run(category="professors")["data"]
    room_ids = [r["room_id"] for r in rooms]
    professor_labels = {f"{p['name']} ({p['id']})": p["id"] for p in professors}

    view_choice = st.selectbox("View schedule for", ["-- Room --"] + room_ids + list(professor_labels.keys()))
    entries = []
    if view_choice in room_ids:
        rows = [c for c in courses if c["room_id"] == view_choice]
        entries = [(m["day"], f"{m['start']}-{m['end']}", c["course_id"]) for c in rows for m in c["meeting_times"]]
    elif view_choice in professor_labels:
        prof_id = professor_labels[view_choice]
        prof = next(p for p in professors if p["id"] == prof_id)
        entries = [(oh["day"], f"{oh['start']}-{oh['end']}", "Office Hours") for oh in prof["office_hours"]]
        entries += [
            (m["day"], f"{m['start']}-{m['end']}", c["course_id"])
            for c in courses
            if c["instructor_id"] == prof_id
            for m in c["meeting_times"]
        ]

    if entries:
        calendar_df = pd.DataFrame(entries, columns=["Day", "Time", "Event"]).sort_values(["Day", "Time"])
        st.dataframe(calendar_df, width="stretch")
    else:
        st.caption("Pick a room or professor above to see their weekly schedule.")

    st.subheader("Analytics")
    c1, c2 = st.columns(2)
    with c1:
        st.caption("Bookings by weekday")
        if confirmed:
            weekdays = [datetime.fromisoformat(b["start_time"]).strftime("%A") for b in confirmed]
            st.bar_chart(pd.Series(weekdays).value_counts())
        else:
            st.caption("No bookings yet.")
    with c2:
        st.caption("Scheduled classes per room")
        room_counts = pd.Series([c["room_id"] for c in courses]).value_counts()
        st.bar_chart(room_counts)


def main() -> None:
    st.title("🎓 AI University Operations Agent")
    st.caption(
        "Scheduling, room allocation, exam conflicts, and office-hour booking — "
        "grounded in structured campus data."
    )

    if "user_name" not in st.session_state:
        st.session_state.user_name = ""

    with st.sidebar:
        st.session_state.user_name = st.text_input(
            "Your name", value=st.session_state.user_name, placeholder="Student or staff name"
        )

    user_id = os.environ.get("APP_USER_ID") or (st.session_state.user_name or "anonymous")
    orch = get_orchestrator(user_id)
    if st.session_state.user_name:
        orch.short_term.set_user_name(st.session_state.user_name)

    render_sidebar(orch)

    chat_tab, dashboard_tab = st.tabs(["Chat", "Dashboard"])
    with chat_tab:
        render_chat_tab(orch)
    with dashboard_tab:
        render_dashboard_tab()


if __name__ == "__main__":
    main()
