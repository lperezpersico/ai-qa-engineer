from langgraph.graph import END, StateGraph

from .nodes import (
    analyze_failure_node,
    execute_test_node,
    explore_dom_node,
    fix_test_node,
    generate_test_node,
)
from .state import AgentState

MAX_ATTEMPTS = 2


def _route_after_execute(state: AgentState) -> str:
    if state.get("execution_result", {}).get("passed"):
        return END
    if state.get("attempts", 0) >= MAX_ATTEMPTS:
        return END
    return "analyze_failure"


def build_graph():
    graph = StateGraph(AgentState)

    graph.add_node("explore_dom", explore_dom_node)
    graph.add_node("generate_test", generate_test_node)
    graph.add_node("execute_test", execute_test_node)
    graph.add_node("analyze_failure", analyze_failure_node)
    graph.add_node("fix_test", fix_test_node)

    graph.set_entry_point("explore_dom")
    graph.add_edge("explore_dom", "generate_test")
    graph.add_edge("generate_test", "execute_test")
    graph.add_conditional_edges(
        "execute_test",
        _route_after_execute,
        {"analyze_failure": "analyze_failure", END: END},
    )
    graph.add_edge("analyze_failure", "fix_test")
    graph.add_edge("fix_test", "execute_test")

    return graph.compile()


compiled_graph = build_graph()
