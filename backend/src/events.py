import asyncio
from typing import Optional

_runs: dict[str, dict] = {}


def register_run(run_id: str, queue: asyncio.Queue, loop: asyncio.AbstractEventLoop) -> None:
    _runs[run_id] = {"queue": queue, "loop": loop, "result": None, "done": False}


def push_event(run_id: str, event: dict) -> None:
    run = _runs.get(run_id)
    if run and not run["done"]:
        try:
            run["loop"].call_soon_threadsafe(run["queue"].put_nowait, event)
        except Exception:
            pass


def set_result(run_id: str, result: dict) -> None:
    run = _runs.get(run_id)
    if not run:
        return
    run["result"] = result
    run["done"] = True
    done_event = {"event": "done", "result": "passed" if result.get("passed") else "failed"}
    try:
        run["loop"].call_soon_threadsafe(run["queue"].put_nowait, done_event)
    except Exception:
        pass


def get_result(run_id: str) -> Optional[dict]:
    run = _runs.get(run_id)
    return run["result"] if run else None


def get_queue(run_id: str) -> Optional[asyncio.Queue]:
    run = _runs.get(run_id)
    return run["queue"] if run else None


def run_exists(run_id: str) -> bool:
    return run_id in _runs
