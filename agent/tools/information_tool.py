"""Information tool: grounded lookups against courses, rooms, professors, and policies."""
from __future__ import annotations

import csv
import json
import os
from typing import Any, Dict, List, Optional

import yaml

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")

SCHEMA = {
    "name": "lookup_university_info",
    "description": (
        "Retrieve grounded facts about courses, rooms, professors/office hours, or "
        "registration/exam policies. Use this before answering any factual question "
        "about the university — never guess these values."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "category": {
                "type": "string",
                "enum": ["courses", "rooms", "professors", "policies"],
                "description": "Which grounded data source to query.",
            },
            "id": {
                "type": "string",
                "description": "Optional: filter to a specific course_id, room_id, or professor_id.",
            },
        },
        "required": ["category"],
    },
}


def _load_courses() -> List[Dict[str, Any]]:
    with open(os.path.join(DATA_DIR, "courses.json"), "r", encoding="utf-8") as f:
        return json.load(f)["courses"]


def _load_rooms() -> List[Dict[str, Any]]:
    with open(os.path.join(DATA_DIR, "rooms.csv"), "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rooms = []
        for row in reader:
            row["capacity"] = int(row["capacity"])
            row["equipment"] = row["equipment"].split(";")
            rooms.append(row)
        return rooms


def _load_professors() -> List[Dict[str, Any]]:
    with open(os.path.join(DATA_DIR, "professors.yaml"), "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["professors"]


def _load_policies() -> Dict[str, Any]:
    with open(os.path.join(DATA_DIR, "policies.yaml"), "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def run(category: str, id: Optional[str] = None) -> Dict[str, Any]:
    """Input schema: {category: courses|rooms|professors|policies, id?: str}.
    Output schema: {ok: bool, data: Any, source: str, error?: {code, message}}.
    Errors are returned as structured data rather than raised, so the orchestrator can
    surface them to the user without inventing an answer.
    """
    try:
        if category == "courses":
            items = _load_courses()
            key = "course_id"
            source = "courses.json"
        elif category == "rooms":
            items = _load_rooms()
            key = "room_id"
            source = "rooms.csv"
        elif category == "professors":
            items = _load_professors()
            key = "id"
            source = "professors.yaml"
        elif category == "policies":
            return {"ok": True, "data": _load_policies(), "source": "policies.yaml", "error": None}
        else:
            return {
                "ok": False,
                "data": None,
                "source": None,
                "error": {"code": "invalid_category", "message": f"Unknown category '{category}'"},
            }

        if id:
            items = [item for item in items if item[key] == id]
            if not items:
                return {
                    "ok": False,
                    "data": None,
                    "source": source,
                    "error": {"code": "not_found", "message": f"No {category[:-1]} with id '{id}'"},
                }
        return {"ok": True, "data": items, "source": source, "error": None}
    except Exception as exc:  # deterministic, structured failure — never raise to the orchestrator
        return {"ok": False, "data": None, "source": None, "error": {"code": "internal_error", "message": str(exc)}}
