"""Tool registry: exposes each tool's Anthropic-compatible schema, python callable, and
confirmation requirement in one place, so the orchestrator never needs domain-specific logic."""
from __future__ import annotations

from typing import Any, Callable, Dict, List

from ..db import Database
from . import action_tool, analysis_tool, information_tool, reporting_tool


class ToolSpec:
    def __init__(
        self,
        name: str,
        schema: Dict[str, Any],
        fn: Callable[..., Dict[str, Any]],
        requires_confirmation: bool,
        category: str,
    ):
        self.name = name
        self.schema = schema
        self.fn = fn
        self.requires_confirmation = requires_confirmation
        self.category = category  # information | analysis | action | reporting

    def __call__(self, **kwargs: Any) -> Dict[str, Any]:
        return self.fn(**kwargs)


def build_registry(db: Database) -> Dict[str, "ToolSpec"]:
    registry: Dict[str, ToolSpec] = {}

    registry[information_tool.SCHEMA["name"]] = ToolSpec(
        information_tool.SCHEMA["name"], information_tool.SCHEMA, information_tool.run, False, "information"
    )
    registry[analysis_tool.SCHEMA["name"]] = ToolSpec(
        analysis_tool.SCHEMA["name"],
        analysis_tool.SCHEMA,
        lambda **kwargs: analysis_tool.run(db, **kwargs),
        False,
        "analysis",
    )
    registry[action_tool.BOOK_SCHEMA["name"]] = ToolSpec(
        action_tool.BOOK_SCHEMA["name"],
        action_tool.BOOK_SCHEMA,
        lambda **kwargs: action_tool.book_office_hour_or_room(db, **kwargs),
        True,
        "action",
    )
    registry[action_tool.CANCEL_SCHEMA["name"]] = ToolSpec(
        action_tool.CANCEL_SCHEMA["name"],
        action_tool.CANCEL_SCHEMA,
        lambda **kwargs: action_tool.cancel_booking(db, **kwargs),
        True,
        "action",
    )
    registry[reporting_tool.SCHEMA["name"]] = ToolSpec(
        reporting_tool.SCHEMA["name"],
        reporting_tool.SCHEMA,
        lambda **kwargs: reporting_tool.run(db, **kwargs),
        False,
        "reporting",
    )
    return registry


def anthropic_tool_schemas(registry: Dict[str, ToolSpec]) -> List[Dict[str, Any]]:
    schemas = []
    for spec in registry.values():
        schema = {k: v for k, v in spec.schema.items() if k != "requires_confirmation"}
        schemas.append(schema)
    return schemas
