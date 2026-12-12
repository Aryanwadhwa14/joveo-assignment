"""LangGraph StateGraph assembly for TalentScout AI."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.nodes.clarify import (
    clarify_interrupt_node,
    make_assess_request_node,
    needs_input_stop_node,
    route_after_assess,
)
from talentscout.nodes.intake import intake_node
from talentscout.nodes.plan import make_plan_search_node
from talentscout.state import TalentScoutState


def build_graph(
    model: ScoutModelProtocol,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    settings: Settings | None = None,
) -> Any:
    """Compile the Phase 1 StateGraph with explicit conditional edges and checkpointer."""
    cfg = settings or Settings.from_env()
    cp = checkpointer if checkpointer is not None else InMemorySaver()

    builder = StateGraph(TalentScoutState)
    builder.add_node("intake", intake_node)
    builder.add_node("assess_request", make_assess_request_node(model, cfg))
    builder.add_node("clarify_interrupt", clarify_interrupt_node)
    builder.add_node("needs_input_stop", needs_input_stop_node)
    builder.add_node("plan_search", make_plan_search_node(model, cfg))

    builder.add_edge(START, "intake")
    builder.add_edge("intake", "assess_request")
    builder.add_conditional_edges(
        "assess_request",
        route_after_assess,
        {
            "clear": "plan_search",
            "clarify": "clarify_interrupt",
            "needs_input": "needs_input_stop",
        },
    )
    builder.add_edge("clarify_interrupt", "assess_request")
    builder.add_edge("plan_search", END)
    builder.add_edge("needs_input_stop", END)

    return builder.compile(checkpointer=cp)


def render_graph_mermaid(compiled_graph: Any) -> str:
    """Return a Mermaid diagram of the compiled StateGraph."""
    return compiled_graph.get_graph().draw_mermaid()
