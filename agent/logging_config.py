"""Structured trace logging: one JSON line per intent classification, tool call, error, or fallback."""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

LOG_PATH_DEFAULT = "logs/trace.jsonl"


class TraceLogger:
    def __init__(self, path: str = LOG_PATH_DEFAULT):
        self.path = path
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)

    def _write(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event_type": event_type,
            **payload,
        }
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, default=str) + "\n")
        return entry

    def log_intent(self, session_id: str, intent: str, confidence: Optional[float] = None) -> Dict[str, Any]:
        return self._write("intent_classified", {"session_id": session_id, "intent": intent, "confidence": confidence})

    def log_tool_call(self, session_id: str, tool_name: str, arguments: Dict[str, Any], result: Any) -> Dict[str, Any]:
        return self._write(
            "tool_call",
            {"session_id": session_id, "tool_name": tool_name, "arguments": arguments, "result": result},
        )

    def log_error(self, session_id: str, message: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        return self._write("error", {"session_id": session_id, "message": message, "context": context or {}})

    def log_fallback(self, session_id: str, reason: str) -> Dict[str, Any]:
        return self._write("fallback", {"session_id": session_id, "reason": reason})

    def log_state_transition(self, session_id: str, from_state: str, to_state: str) -> Dict[str, Any]:
        return self._write(
            "state_transition", {"session_id": session_id, "from_state": from_state, "to_state": to_state}
        )

    def recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not os.path.exists(self.path):
            return []
        with open(self.path, "r", encoding="utf-8") as f:
            lines = f.readlines()[-limit:]
        return [json.loads(line) for line in lines if line.strip()]
