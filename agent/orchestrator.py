"""Orchestrator: the explicit workflow state machine required by the project brief.

The LLM (agent/llm_client.py) proposes the next tool call or a final answer, but this
module — not the model — decides what actually happens: it validates arguments before
any execution, gates every state-changing tool behind an explicit user confirmation,
caps the number of model+tool iterations per turn, and logs every transition, tool call,
error, and fallback event via agent/logging_config.py.

States: IDLE -> CLASSIFY_INTENT -> GATHER_INFO -> ANALYZE -> CONFIRM_ACTION ->
        EXECUTE_ACTION -> REPORT -> IDLE, with a parallel FALLBACK branch.
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Dict, List, Optional

from .llm_client import LLMClient
from .logging_config import TraceLogger
from .memory import LongTermMemory, ShortTermMemory, WorkingMemory
from .tools.registry import anthropic_tool_schemas, build_registry

MAX_ITERATIONS = 6

CONFIRM_WORDS = {
    "yes", "y", "confirm", "confirmed", "approve", "approved", "go ahead", "do it", "proceed", "sure", "ok", "okay",
}
DENY_WORDS = {
    "no", "n", "cancel", "stop", "don't", "do not", "deny", "denied", "reject", "abort", "nevermind",
}


def _classify_confirmation(text: str) -> Optional[bool]:
    """Deterministic (non-LLM) yes/no gate for state-changing actions — a false-positive
    confirmation on a state-changing action is unacceptable, so this is never left to
    model interpretation."""
    normalized = text.strip().lower()
    if any(normalized == w or normalized.startswith(w + " ") for w in CONFIRM_WORDS):
        return True
    if any(normalized == w or normalized.startswith(w + " ") for w in DENY_WORDS):
        return False
    return None


def _serialize(result: Any) -> str:
    return json.dumps(result, default=str)


class Orchestrator:
    def __init__(
        self,
        db: Any,
        system_prompt: str,
        safety_patterns: List[str],
        session_id: Optional[str] = None,
        long_term_memory: Optional[LongTermMemory] = None,
        llm_client: Optional[LLMClient] = None,
        log_path: Optional[str] = None,
    ):
        self.db = db
        self.system_prompt = system_prompt
        self.safety_patterns = [p.lower() for p in safety_patterns]
        self.session_id = session_id or str(uuid.uuid4())
        self.registry = build_registry(db)
        self.tool_schemas = anthropic_tool_schemas(self.registry)
        self.short_term = ShortTermMemory()
        self.working = WorkingMemory()
        self.long_term = long_term_memory
        self.tracer = TraceLogger(log_path) if log_path else TraceLogger()
        self._llm = llm_client  # lazy default: lets tests inject a FakeLLM

    def _llm_client(self) -> LLMClient:
        if self._llm is None:
            self._llm = LLMClient()
        return self._llm

    def _matches_safety_pattern(self, text: str) -> Optional[str]:
        lowered = text.lower()
        for pattern in self.safety_patterns:
            if pattern in lowered:
                return pattern
        return None

    # ---- public entrypoint ----

    def handle_message(self, user_text: str) -> str:
        self.short_term.add("user", user_text)

        # 1. The confirmation gate always takes priority: if we're waiting on a yes/no,
        #    nothing else runs until it's resolved.
        if self.working.pending_confirmation is not None:
            decision = _classify_confirmation(user_text)
            if decision is True:
                return self._execute_pending_confirmation()
            if decision is False:
                tool_name = self.working.pending_confirmation["tool_name"]
                self.working.pending_confirmation = None
                self.tracer.log_state_transition(self.session_id, "CONFIRM_ACTION", "IDLE")
                self.working.workflow_state = "IDLE"
                reply = f"Okay, I won't run **{tool_name}**. Let me know if you'd like to do something else."
                self.short_term.add("assistant", reply)
                return reply
            reply = "I still need an explicit yes or no before I proceed — please confirm or cancel."
            self.short_term.add("assistant", reply)
            return reply

        # 2. Deterministic safety / out-of-scope short-circuit — no LLM call at all, so
        #    known misuse patterns never depend on model judgment.
        matched = self._matches_safety_pattern(user_text)
        if matched:
            return self._fallback(reason=f"safety_pattern:{matched}")

        # 3. Otherwise, run the bounded model+tool loop.
        return self._run_model_loop()

    # ---- internal states ----

    def _fallback(self, reason: str) -> str:
        self.tracer.log_fallback(self.session_id, reason)
        self.working.reset_task()
        self.working.workflow_state = "FALLBACK"
        self.tracer.log_state_transition(self.session_id, "CLASSIFY_INTENT", "FALLBACK")
        handoff_id = f"HD-{uuid.uuid4().hex[:8]}"
        reply = (
            "I can't help with that directly — it's outside what this assistant is authorized to do, "
            "or it isn't something I can verify against the data I have. "
            f"I've created a simulated handoff ticket **{handoff_id}** for a human specialist to follow up. "
            "Is there something else, within scope, that I can help with?"
        )
        self.working.workflow_state = "IDLE"
        self.short_term.add("assistant", reply)
        return reply

    def _run_model_loop(self) -> str:
        self.working.workflow_state = "CLASSIFY_INTENT"
        self.tracer.log_state_transition(self.session_id, "IDLE", "CLASSIFY_INTENT")

        messages: List[Dict[str, Any]] = list(self.short_term.history())

        for _ in range(MAX_ITERATIONS):
            try:
                response = self._llm_client().complete(
                    system=self.system_prompt, messages=messages, tools=self.tool_schemas
                )
            except Exception as exc:  # noqa: BLE001 — missing/invalid API key, network/auth errors, etc.
                self.tracer.log_error(self.session_id, f"LLM call failed: {exc}")
                self.working.workflow_state = "IDLE"
                reply = f"I couldn't reach the reasoning core: {exc}"
                self.short_term.add("assistant", reply)
                return reply

            text_parts: List[str] = []
            tool_use_block = None
            for block in response.content:
                if block.type == "text":
                    text_parts.append(block.text)
                elif block.type == "tool_use":
                    tool_use_block = block

            if tool_use_block is None:
                final_text = "\n".join(t for t in text_parts if t).strip() or "I don't have a grounded answer for that."
                self.working.workflow_state = "IDLE"
                self.tracer.log_state_transition(self.session_id, "REPORT", "IDLE")
                self.short_term.add("assistant", final_text)
                return final_text

            tool_name = tool_use_block.name
            tool_args: Dict[str, Any] = tool_use_block.input or {}
            spec = self.registry.get(tool_name)

            if spec is None:
                self.tracer.log_error(self.session_id, f"Unknown tool '{tool_name}' requested", {"args": tool_args})
                messages.append({"role": "assistant", "content": response.content})
                messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": tool_use_block.id,
                                "content": f"Error: tool '{tool_name}' does not exist.",
                                "is_error": True,
                            }
                        ],
                    }
                )
                continue

            # Explicit argument validation before any execution.
            missing = [f for f in spec.schema["input_schema"].get("required", []) if f not in tool_args]
            if missing:
                self.working.current_intent = tool_name
                self.working.collected_fields = tool_args
                self.working.missing_fields = missing
                self.working.workflow_state = "GATHER_INFO"
                self.tracer.log_state_transition(self.session_id, "CLASSIFY_INTENT", "GATHER_INFO")
                reply = f"Before I can do that, I need a bit more information: {', '.join(missing)}. Could you provide it?"
                self.short_term.add("assistant", reply)
                return reply

            if spec.requires_confirmation:
                self.working.pending_confirmation = {"tool_name": tool_name, "arguments": tool_args}
                self.working.workflow_state = "CONFIRM_ACTION"
                self.tracer.log_state_transition(self.session_id, "ANALYZE", "CONFIRM_ACTION")
                reply = (
                    f"I'm ready to run **{tool_name}** with: {tool_args}. "
                    "This changes stored records, so please confirm (yes/no) before I proceed."
                )
                self.short_term.add("assistant", reply)
                return reply

            self.working.workflow_state = {
                "information": "GATHER_INFO",
                "analysis": "ANALYZE",
                "reporting": "REPORT",
            }.get(spec.category, "ANALYZE")

            try:
                result = spec(**tool_args)
            except TypeError as exc:
                result = {"ok": False, "data": None, "error": {"code": "invalid_arguments", "message": str(exc)}}
            except Exception as exc:  # noqa: BLE001 — tool failures must never crash the loop
                result = {"ok": False, "data": None, "error": {"code": "internal_error", "message": str(exc)}}

            self.working.latest_tool_result = result
            self.tracer.log_tool_call(self.session_id, tool_name, tool_args, result)

            messages.append({"role": "assistant", "content": response.content})
            messages.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": tool_use_block.id, "content": _serialize(result)}
                    ],
                }
            )

        return self._fallback(reason="max_iterations_exceeded")

    def _execute_pending_confirmation(self) -> str:
        pending = self.working.pending_confirmation
        tool_name = pending["tool_name"]
        tool_args = pending["arguments"]
        spec = self.registry[tool_name]

        self.working.workflow_state = "EXECUTE_ACTION"
        self.tracer.log_state_transition(self.session_id, "CONFIRM_ACTION", "EXECUTE_ACTION")

        try:
            result = spec(**tool_args)
        except TypeError as exc:
            result = {"ok": False, "data": None, "error": {"code": "invalid_arguments", "message": str(exc)}}
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "data": None, "error": {"code": "internal_error", "message": str(exc)}}

        self.working.latest_tool_result = result
        self.working.pending_confirmation = None
        self.tracer.log_tool_call(self.session_id, tool_name, tool_args, result)

        if result.get("ok"):
            reply = f"Done — **{tool_name}** succeeded. Result: {result.get('data')}"
        else:
            error = result.get("error") or {}
            reply = f"I did not proceed — **{tool_name}** was rejected: {error.get('message', 'unknown error')}"

        self.working.workflow_state = "IDLE"
        self.tracer.log_state_transition(self.session_id, "EXECUTE_ACTION", "IDLE")
        self.short_term.add("assistant", reply)
        return reply
