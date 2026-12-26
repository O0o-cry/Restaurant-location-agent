from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph


class ChatState(TypedDict, total=False):
    project_id: str
    text: str
    scenario_id: str | None
    parsed: dict[str, Any]
    sites: list[Any]
    scenario_id_used: str | None
    version: dict[str, Any] | None
    result: dict[str, Any] | None
    reply: str
    missing_slots: list[str]
    needs_confirmation: bool
    report: dict[str, Any] | None
    suggestions: list[str]
    response: dict[str, Any]


def build_chat_graph(service: Any):
    graph = StateGraph(ChatState)
    graph.add_node("parse", service._node_parse)
    graph.add_node("workflow", service._node_workflow)
    graph.add_node("action", service._node_action)
    graph.add_node("compare", service._node_compare)
    graph.add_node("simple", service._node_simple)
    graph.add_node("compose", service._node_compose)

    graph.add_edge(START, "parse")
    graph.add_conditional_edges(
        "parse",
        service._route_after_parse,
        {
            "workflow": "workflow",
            "action": "action",
            "compare": "compare",
            "simple": "simple",
        },
    )
    graph.add_edge("workflow", "compose")
    graph.add_edge("action", "compose")
    graph.add_edge("compare", "compose")
    graph.add_edge("simple", "compose")
    graph.add_edge("compose", END)
    return graph.compile()
