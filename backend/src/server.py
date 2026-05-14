import asyncio
import json
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from . import events
from .agent import compiled_graph
from .state import AgentState

BASE_DIR = Path(__file__).parent.parent.resolve()

app = FastAPI(title="AI QA Engineer Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

(BASE_DIR / "screenshots").mkdir(exist_ok=True)
(BASE_DIR / "runs").mkdir(exist_ok=True)

app.mount("/screenshots", StaticFiles(directory=str(BASE_DIR / "screenshots")), name="screenshots")


class RunRequest(BaseModel):
    url: str
    description: str


def _run_agent(run_id: str, url: str, description: str) -> None:
    initial_state: AgentState = {
        "url": url,
        "description": description,
        "run_id": run_id,
        "dom_snapshot": "",
        "generated_script": "",
        "execution_result": {},
        "failure_analysis": {},
        "fixed_script": "",
        "attempts": 0,
        "logs": [],
    }

    try:
        final_state = compiled_graph.invoke(initial_state)
        result = {
            "passed": final_state.get("execution_result", {}).get("passed", False),
            "script": final_state.get("fixed_script") or final_state.get("generated_script", ""),
            "screenshots": final_state.get("execution_result", {}).get("screenshots", []),
            "logs": final_state.get("logs", []),
            "attempts": final_state.get("attempts", 0),
        }
    except Exception as exc:
        result = {
            "passed": False,
            "script": "",
            "screenshots": [],
            "logs": [{"timestamp": "", "node": "agent", "message": str(exc), "level": "error"}],
            "attempts": 0,
            "error": str(exc),
        }

    events.set_result(run_id, result)


@app.post("/run")
async def start_run(body: RunRequest, background_tasks: BackgroundTasks):
    run_id = str(uuid4())
    queue: asyncio.Queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    events.register_run(run_id, queue, loop)
    background_tasks.add_task(_run_agent, run_id, body.url, body.description)

    return {"run_id": run_id}


@app.get("/run/{run_id}/stream")
async def stream_run(run_id: str):
    if not events.run_exists(run_id):
        raise HTTPException(status_code=404, detail="Run not found")

    queue = events.get_queue(run_id)

    async def generator():
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield {"data": json.dumps(event)}
                if event.get("event") == "done":
                    break
            except asyncio.TimeoutError:
                yield {"data": json.dumps({"event": "ping"})}

    return EventSourceResponse(generator())


@app.get("/run/{run_id}/result")
async def get_result(run_id: str):
    if not events.run_exists(run_id):
        raise HTTPException(status_code=404, detail="Run not found")

    result = events.get_result(run_id)
    if result is None:
        raise HTTPException(status_code=202, detail="Run still in progress")

    return result


@app.get("/health")
async def health():
    return {"status": "ok"}
