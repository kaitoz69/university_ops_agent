"""Scripted stand-in for LLMClient so orchestrator control flow can be tested
deterministically without any network call or API key."""
from __future__ import annotations

from typing import Any, Dict, List


class FakeTextBlock:
    type = "text"

    def __init__(self, text: str):
        self.text = text


class FakeToolUseBlock:
    type = "tool_use"

    def __init__(self, name: str, input: Dict[str, Any], id: str = "tool_1"):  # noqa: A002
        self.name = name
        self.input = input
        self.id = id


class FakeResponse:
    def __init__(self, content: List[Any]):
        self.content = content


class FakeLLM:
    """Returns a queued sequence of responses, one per call to complete()."""

    def __init__(self, responses: List[FakeResponse]):
        self._responses = list(responses)
        self.call_count = 0

    def complete(self, system: str, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> FakeResponse:
        self.call_count += 1
        if not self._responses:
            raise AssertionError("FakeLLM ran out of scripted responses")
        return self._responses.pop(0)
