"""Memory layer: short-term conversation, explicit working memory, optional long-term store."""
from __future__ import annotations

import json
import os
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any, Deque, Dict, List, Optional


class ShortTermMemory:
    """Rolling conversation history for the active session (mandatory)."""

    def __init__(self, max_turns: int = 20):
        self.user_name: Optional[str] = None
        self._messages: Deque[Dict[str, str]] = deque(maxlen=max_turns * 2)

    def add(self, role: str, content: str) -> None:
        self._messages.append({"role": role, "content": content})

    def history(self) -> List[Dict[str, str]]:
        return list(self._messages)

    def set_user_name(self, name: str) -> None:
        self.user_name = name


@dataclass
class WorkingMemory:
    """Explicit task state (mandatory) — mirrors the proposal's required fields exactly."""

    current_intent: Optional[str] = None
    collected_fields: Dict[str, Any] = field(default_factory=dict)
    missing_fields: List[str] = field(default_factory=list)
    pending_confirmation: Optional[Dict[str, Any]] = None
    latest_tool_result: Optional[Dict[str, Any]] = None
    workflow_state: str = "IDLE"

    def reset_task(self) -> None:
        self.current_intent = None
        self.collected_fields = {}
        self.missing_fields = []
        self.pending_confirmation = None
        self.workflow_state = "IDLE"

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


class LongTermMemory:
    """Optional cross-session preference store (bonus). One JSON file per user id."""

    def __init__(self, storage_dir: str, user_id: Optional[str]):
        self.storage_dir = storage_dir
        self.user_id = user_id or None
        os.makedirs(storage_dir, exist_ok=True)

    def _path(self) -> Optional[str]:
        if not self.user_id:
            return None
        safe_id = "".join(c for c in self.user_id if c.isalnum() or c in ("-", "_")) or "anonymous"
        return os.path.join(self.storage_dir, f"{safe_id}.json")

    def load(self) -> Dict[str, Any]:
        path = self._path()
        if not path or not os.path.exists(path):
            return {}
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    def save(self, preferences: Dict[str, Any]) -> None:
        path = self._path()
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(preferences, f, indent=2)

    def update(self, **kwargs: Any) -> Dict[str, Any]:
        prefs = self.load()
        prefs.update(kwargs)
        self.save(prefs)
        return prefs
