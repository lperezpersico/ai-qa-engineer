import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import events
from .browser import extract_dom
from .llm import analyze_failure, fix_test_script, generate_test_script
from .state import AgentState

BASE_DIR = Path(__file__).parent.parent.resolve()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _screenshots_dir(state: AgentState) -> Path:
    d = BASE_DIR / "screenshots" / state["run_id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _runs_dir(state: AgentState) -> Path:
    d = BASE_DIR / "runs" / state["run_id"]
    d.mkdir(parents=True, exist_ok=True)
    return d


def _emit(state: AgentState, node: str, message: str, level: str = "info", screenshot_url: str | None = None) -> dict:
    entry: dict = {"timestamp": _now(), "node": node, "message": message, "level": level}
    if screenshot_url:
        entry["screenshot_url"] = screenshot_url
    events.push_event(state["run_id"], entry)
    return entry


# ── nodes ────────────────────────────────────────────────────────────────────


def explore_dom_node(state: AgentState) -> dict:
    node = "explore_dom"
    logs = list(state.get("logs", []))

    try:
        logs.append(_emit(state, node, f"Opening {state['url']}"))

        screenshots_dir = _screenshots_dir(state)
        screenshot_path = str(screenshots_dir / "01_initial.png")

        dom_snapshot = extract_dom(state["url"], screenshot_path)

        screenshot_url = f"/screenshots/{state['run_id']}/01_initial.png"
        logs.append(_emit(state, node, "DOM extracted — screenshot taken", screenshot_url=screenshot_url))

        return {"dom_snapshot": dom_snapshot, "logs": logs}

    except Exception as exc:
        logs.append(_emit(state, node, f"Error: {exc}", "error"))
        return {"dom_snapshot": f"ERROR: {exc}", "logs": logs}


def generate_test_node(state: AgentState) -> dict:
    node = "generate_test"
    logs = list(state.get("logs", []))

    try:
        logs.append(_emit(state, node, "Generating test script with Claude"))

        screenshots_dir = _screenshots_dir(state)
        runs_dir = _runs_dir(state)

        script = generate_test_script(
            dom_snapshot=state["dom_snapshot"],
            description=state["description"],
            url=state["url"],
            screenshots_dir=str(screenshots_dir),
        )

        script_path = runs_dir / "test_generated.py"
        script_path.write_text(script)

        logs.append(_emit(state, node, f"Script saved to {script_path}"))
        return {"generated_script": script, "logs": logs}

    except Exception as exc:
        logs.append(_emit(state, node, f"Error generating test: {exc}", "error"))
        return {"generated_script": "", "logs": logs}


def execute_test_node(state: AgentState) -> dict:
    node = "execute_test"
    logs = list(state.get("logs", []))
    attempts = state.get("attempts", 0)

    script = state.get("fixed_script") or state.get("generated_script", "")
    if not script:
        logs.append(_emit(state, node, "No script to execute", "error"))
        return {
            "execution_result": {"passed": False, "error": "No script available", "screenshots": []},
            "logs": logs,
        }

    label = f"fix attempt {attempts}" if attempts else "generated script"
    logs.append(_emit(state, node, f"Executing test ({label})"))

    runs_dir = _runs_dir(state)
    screenshots_dir = _screenshots_dir(state)
    script_path = runs_dir / f"test_run_{attempts}.py"
    script_path.write_text(script)

    try:
        proc = subprocess.run(
            [sys.executable, str(script_path)],
            capture_output=True,
            text=True,
            timeout=120,
        )
        passed = proc.returncode == 0
        output = (proc.stdout + proc.stderr).strip()

        screenshots = sorted(
            f"/screenshots/{state['run_id']}/{p.name}"
            for p in screenshots_dir.glob("step_*.png")
        )

        if passed:
            logs.append(_emit(state, node, "Test passed"))
        else:
            logs.append(_emit(state, node, f"Test failed: {output[:400]}", "error"))

        return {
            "execution_result": {
                "passed": passed,
                "error": None if passed else output,
                "screenshots": screenshots,
            },
            "logs": logs,
        }

    except subprocess.TimeoutExpired:
        logs.append(_emit(state, node, "Test timed out after 120 s", "error"))
        return {
            "execution_result": {"passed": False, "error": "Timeout after 120 s", "screenshots": []},
            "logs": logs,
        }
    except Exception as exc:
        logs.append(_emit(state, node, f"Execution error: {exc}", "error"))
        return {
            "execution_result": {"passed": False, "error": str(exc), "screenshots": []},
            "logs": logs,
        }


def analyze_failure_node(state: AgentState) -> dict:
    node = "analyze_failure"
    logs = list(state.get("logs", []))

    try:
        logs.append(_emit(state, node, "Analyzing failure with Claude"))

        script = state.get("fixed_script") or state.get("generated_script", "")
        error = state.get("execution_result", {}).get("error", "Unknown error")

        analysis = analyze_failure(
            script=script,
            error=error,
            dom_snapshot=state.get("dom_snapshot", ""),
        )

        logs.append(_emit(state, node, f"Root cause: {analysis.get('reason', 'unknown')}"))
        return {"failure_analysis": analysis, "logs": logs}

    except Exception as exc:
        logs.append(_emit(state, node, f"Error analyzing failure: {exc}", "error"))
        return {
            "failure_analysis": {"failed_line": "", "reason": str(exc), "suggested_fix": ""},
            "logs": logs,
        }


def fix_test_node(state: AgentState) -> dict:
    node = "fix_test"
    logs = list(state.get("logs", []))
    attempt_num = state.get("attempts", 0) + 1

    try:
        logs.append(_emit(state, node, f"Applying fix (attempt {attempt_num})"))

        script = state.get("fixed_script") or state.get("generated_script", "")
        analysis = state.get("failure_analysis", {})

        fixed = fix_test_script(script=script, analysis=analysis)

        runs_dir = _runs_dir(state)
        fix_path = runs_dir / f"test_fixed_{attempt_num}.py"
        fix_path.write_text(fixed)

        logs.append(_emit(state, node, f"Fixed script saved to {fix_path}"))
        return {"fixed_script": fixed, "attempts": attempt_num, "logs": logs}

    except Exception as exc:
        logs.append(_emit(state, node, f"Error fixing test: {exc}", "error"))
        return {"fixed_script": "", "attempts": attempt_num, "logs": logs}
