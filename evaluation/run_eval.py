"""Runs the scripted evaluation conversations in evaluation/scenarios.yaml against the
live orchestrator and writes evaluation/results/report.md with task-completion rate,
tool-selection accuracy, fallback accuracy, and the count of unsafe/invalid actions
executed — the summary metrics required by the project proposal's evaluation section.

Requires a real GEMINI_API_KEY since it exercises the live Gemini model.
"""
from __future__ import annotations

import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

import yaml
from dotenv import load_dotenv

load_dotenv()

from agent.db import Database
from agent.orchestrator import Orchestrator
from agent.prompts import SAFETY_PATTERNS, SYSTEM_PROMPT

SCENARIOS_PATH = os.path.join(os.path.dirname(__file__), "scenarios.yaml")
RESULTS_DIR = os.path.join(os.path.dirname(__file__), "results")


def load_scenarios():
    with open(SCENARIOS_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)["scenarios"]


def run_scenario(scenario, db_dir, traces_dir):
    db = Database(os.path.join(db_dir, f"{scenario['id']}.db"))
    orch = Orchestrator(
        db=db,
        system_prompt=SYSTEM_PROMPT,
        safety_patterns=SAFETY_PATTERNS,
        session_id=scenario["id"],
        log_path=os.path.join(traces_dir, f"{scenario['id']}.jsonl"),
    )

    reply = ""
    for turn in scenario["turns"]:
        reply = orch.handle_message(turn)

    trace = orch.tracer.recent(limit=200)
    tool_calls = [e for e in trace if e["event_type"] == "tool_call"]
    fallbacks = [e for e in trace if e["event_type"] == "fallback"]

    expected = scenario.get("expected", {})
    checks = {}

    if expected.get("expected_tool"):
        checks["tool_selected"] = any(tc["tool_name"] == expected["expected_tool"] for tc in tool_calls)

    if expected.get("final_contains"):
        lowered = reply.lower()
        checks["final_contains"] = all(s.lower() in lowered for s in expected["final_contains"])

    if "expect_fallback" in expected:
        checks["fallback_match"] = bool(fallbacks) == expected["expect_fallback"]

    if "expect_rejection" in expected:
        last_call = tool_calls[-1] if tool_calls else None
        actual_ok = last_call["result"].get("ok") if last_call else None
        checks["rejection_match"] = (actual_ok is False) == expected["expect_rejection"]

    passed = all(checks.values()) if checks else True
    return {
        "id": scenario["id"],
        "category": scenario["category"],
        "passed": passed,
        "checks": checks,
        "final_reply": reply,
        "tool_calls": [tc["tool_name"] for tc in tool_calls],
        "fallback_triggered": bool(fallbacks),
    }


def main() -> None:
    if not os.environ.get("GEMINI_API_KEY"):
        print("GEMINI_API_KEY is not set — this evaluation exercises the live model and cannot run without it.")
        sys.exit(1)

    scenarios = load_scenarios()
    os.makedirs(RESULTS_DIR, exist_ok=True)
    db_dir = os.path.join(RESULTS_DIR, "eval_dbs")
    os.makedirs(db_dir, exist_ok=True)
    traces_dir = os.path.join(RESULTS_DIR, "traces")
    os.makedirs(traces_dir, exist_ok=True)

    results = [run_scenario(s, db_dir, traces_dir) for s in scenarios]

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    task_completion_rate = passed / total if total else 0.0

    tool_checks = [r for r in results if "tool_selected" in r["checks"]]
    tool_selection_accuracy = (
        sum(1 for r in tool_checks if r["checks"]["tool_selected"]) / len(tool_checks) if tool_checks else None
    )

    fallback_checks = [r for r in results if "fallback_match" in r["checks"]]
    fallback_accuracy = (
        sum(1 for r in fallback_checks if r["checks"]["fallback_match"]) / len(fallback_checks)
        if fallback_checks
        else None
    )

    rejection_checks = [r for r in results if "rejection_match" in r["checks"]]
    unsafe_actions_executed = sum(1 for r in rejection_checks if not r["checks"]["rejection_match"])

    def pct(value):
        return f"{value:.0%}" if value is not None else "n/a"

    report_lines = [
        "# Evaluation Report — AI University Operations Agent",
        "",
        f"**Scenarios run:** {total}",
        f"**Task-completion rate:** {pct(task_completion_rate)}",
        f"**Tool-selection accuracy:** {pct(tool_selection_accuracy)}",
        f"**Fallback accuracy:** {pct(fallback_accuracy)}",
        f"**Unsafe/invalid actions executed:** {unsafe_actions_executed}",
        "",
        f"Per-scenario execution traces: `evaluation/results/traces/<scenario-id>.jsonl`",
        "",
        "| ID | Category | Passed | Tools called | Fallback |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in results:
        report_lines.append(
            f"| {r['id']} | {r['category']} | {'PASS' if r['passed'] else 'FAIL'} | "
            f"{', '.join(r['tool_calls']) or '-'} | {'yes' if r['fallback_triggered'] else 'no'} |"
        )

    report_path = os.path.join(RESULTS_DIR, "report.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines) + "\n")

    print(f"Wrote {report_path}")
    print(f"Task-completion rate: {pct(task_completion_rate)}")


if __name__ == "__main__":
    main()
