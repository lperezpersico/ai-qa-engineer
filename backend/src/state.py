from typing import TypedDict


class AgentState(TypedDict, total=False):
    url: str
    description: str
    run_id: str
    dom_snapshot: str
    generated_script: str
    execution_result: dict
    failure_analysis: dict
    fixed_script: str
    attempts: int
    logs: list[dict]
