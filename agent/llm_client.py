"""Google Gemini wrapper: the LLM reasoning core. It interprets requests and proposes
the next tool call or a final answer — the orchestrator, not the model, decides what
actually happens with that proposal.

This class exposes the same complete(system, messages, tools) -> response.content[...]
interface regardless of provider (response.content is a list of blocks, each with a
`.type` of "text" or "tool_use") so agent/orchestrator.py never needs to know which LLM
backend is behind it. Verified against google-genai==2.10.0's actual API surface.
"""
from __future__ import annotations

import os
import uuid
from typing import Any, Dict, List, Optional

from google import genai
from google.genai import types

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
MAX_TOKENS = 1024


class TextBlock:
    type = "text"

    def __init__(self, text: str):
        self.text = text


class ToolUseBlock:
    type = "tool_use"

    def __init__(self, name: str, input: Dict[str, Any], id: str):  # noqa: A002
        self.name = name
        self.input = input
        self.id = id


class _Response:
    def __init__(self, content: List[Any]):
        self.content = content


def _block_type(block: Any) -> Optional[str]:
    return block.get("type") if isinstance(block, dict) else getattr(block, "type", None)


def _block_field(block: Any, field: str) -> Any:
    return block.get(field) if isinstance(block, dict) else getattr(block, field, None)


def _build_tool_name_index(messages: List[Dict[str, Any]]) -> Dict[str, str]:
    """Recovers each tool_use_id -> tool name. Gemini's function-response part needs the
    function *name*; the tool_result messages the orchestrator builds only carry the
    opaque tool_use_id, so we look up the matching tool_use block earlier in the
    conversation to recover the name."""
    index: Dict[str, str] = {}
    for message in messages:
        content = message.get("content")
        if not isinstance(content, list):
            continue
        for block in content:
            if _block_type(block) == "tool_use":
                block_id = _block_field(block, "id")
                name = _block_field(block, "name")
                if block_id and name:
                    index[block_id] = name
    return index


class LLMClient:
    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
        self._client = genai.Client(api_key=api_key)
        self.model = model or DEFAULT_MODEL

    def complete(self, system: str, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> _Response:
        tool_name_index = _build_tool_name_index(messages)
        contents = self._to_gemini_contents(messages, tool_name_index)
        gemini_tools = [
            types.Tool(
                function_declarations=[
                    types.FunctionDeclaration(
                        name=tool["name"],
                        description=tool.get("description", ""),
                        parameters_json_schema=tool["input_schema"],
                    )
                    for tool in tools
                ]
            )
        ]

        response = self._client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system,
                tools=gemini_tools,
                max_output_tokens=MAX_TOKENS,
            ),
        )

        blocks: List[Any] = []
        candidate = response.candidates[0]
        for part in candidate.content.parts:
            if part.text:
                blocks.append(TextBlock(part.text))
            elif part.function_call:
                fc = part.function_call
                call_id = fc.id or f"call_{uuid.uuid4().hex[:8]}"
                blocks.append(ToolUseBlock(name=fc.name, input=dict(fc.args or {}), id=call_id))
        return _Response(blocks)

    def _to_gemini_contents(
        self, messages: List[Dict[str, Any]], tool_name_index: Dict[str, str]
    ) -> List[types.Content]:
        contents: List[types.Content] = []
        for message in messages:
            role = "model" if message["role"] == "assistant" else "user"
            content = message["content"]

            if isinstance(content, str):
                contents.append(types.Content(role=role, parts=[types.Part.from_text(text=content)]))
                continue

            parts = []
            for block in content:
                block_type = _block_type(block)
                if block_type == "text":
                    parts.append(types.Part.from_text(text=_block_field(block, "text")))
                elif block_type == "tool_use":
                    parts.append(
                        types.Part.from_function_call(
                            name=_block_field(block, "name"), args=_block_field(block, "input") or {}
                        )
                    )
                elif block_type == "tool_result":
                    tool_use_id = _block_field(block, "tool_use_id")
                    name = tool_name_index.get(tool_use_id, "unknown_tool")
                    result_text = _block_field(block, "content") or ""
                    parts.append(types.Part.from_function_response(name=name, response={"result": result_text}))
            if parts:
                contents.append(types.Content(role=role, parts=parts))
        return contents
