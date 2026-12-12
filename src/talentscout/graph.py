"""LangGraph StateGraph assembly for TalentScout AI."""

from __future__ import annotations

from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore

from talentscout.config import Settings
from talentscout.models import ScoutModelProtocol
from talentscout.nodes.analyze import (
    aggregate_node,
    fan_out_batches,
    make_analyze_batch_worker,
    make_prepare_batches_node,
)
from talentscout.nodes.brief import (
    make_generate_brief_node,
    validate_evidence_and_export_node,
)
from talentscout.nodes.clarify import (
    clarify_interrupt_node,
    make_assess_request_node,
    needs_input_stop_node,
    route_after_assess,
)
from talentscout.nodes.gather import (
    make_agent_decide_tool_node,
    make_broaden_search_node,
    make_execute_jobs_tool_node,
    make_normalize_dedupe_filter_node,
    make_route_after_filter,
    route_after_decide,
)
from talentscout.nodes.intake import intake_node
from talentscout.nodes.plan import (
    make_plan_search_node,
    plan_approval_interrupt_node,
    route_after_plan,
    route_after_plan_approval,
)
from talentscout.state import TalentScoutState
from talentscout.tools.adzuna import AdzunaClient, make_search_jobs_tool


def build_graph(
    model: ScoutModelProtocol,
    *,
    checkpointer: BaseCheckpointSaver[Any] | None = None,
    store: BaseStore | None = None,
    settings: Settings | None = None,
    search_client: AdzunaClient | None = None,
) -> Any:
    """Compile the StateGraph with explicit conditional edges, checkpointer, and store."""
    cfg = settings or Settings.from_env()
    cp = checkpointer if checkpointer is not None else InMemorySaver()
    mem_store = store if store is not None else InMemoryStore()
    client = search_client or AdzunaClient()
    search_tool = make_search_jobs_tool(client)

    builder = StateGraph(TalentScoutState)
    builder.add_node("intake", intake_node)
    builder.add_node("assess_request", make_assess_request_node(model, cfg))
    builder.add_node("clarify_interrupt", clarify_interrupt_node)
    builder.add_node("needs_input_stop", needs_input_stop_node)
    builder.add_node("plan_search", make_plan_search_node(model, cfg))
    builder.add_node("plan_approval_interrupt", plan_approval_interrupt_node)
    builder.add_node("agent_decide_tool", make_agent_decide_tool_node(model, search_tool, cfg))
    builder.add_node("execute_jobs_tool", make_execute_jobs_tool_node(search_tool, cfg))
    builder.add_node("normalize_dedupe_filter", make_normalize_dedupe_filter_node(model, cfg))
    builder.add_node("broaden_search", make_broaden_search_node(cfg))
    builder.add_node("prepare_batches", make_prepare_batches_node(cfg))
    builder.add_node(
        "analyze_batch",
        make_analyze_batch_worker(model, max_concurrency=cfg.max_batch_concurrency),
    )
    builder.add_node("aggregate", aggregate_node)
    builder.add_node("generate_brief", make_generate_brief_node(model))
    builder.add_node("validate_evidence_and_export", validate_evidence_and_export_node)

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
    builder.add_conditional_edges(
        "plan_search",
        route_after_plan,
        {
            "approve_plan": "plan_approval_interrupt",
            "gather": "agent_decide_tool",
            "stop": "needs_input_stop",
        },
    )
    builder.add_conditional_edges(
        "plan_approval_interrupt",
        route_after_plan_approval,
        {
            "gather": "agent_decide_tool",
            "stop": "needs_input_stop",
        },
    )
    builder.add_conditional_edges(
        "agent_decide_tool",
        route_after_decide,
        {
            "execute": "execute_jobs_tool",
            "check_sufficiency": "normalize_dedupe_filter",
        },
    )
    builder.add_edge("execute_jobs_tool", "normalize_dedupe_filter")
    builder.add_conditional_edges(
        "normalize_dedupe_filter",
        make_route_after_filter(cfg),
        {
            "more": "agent_decide_tool",
            "broaden": "broaden_search",
            "done": "prepare_batches",
        },
    )
    builder.add_edge("broaden_search", "agent_decide_tool")
    builder.add_conditional_edges(
        "prepare_batches",
        fan_out_batches,
        {"aggregate": "aggregate", "analyze_batch": "analyze_batch"},
    )
    builder.add_edge("analyze_batch", "aggregate")
    builder.add_edge("aggregate", "generate_brief")
    builder.add_edge("generate_brief", "validate_evidence_and_export")
    builder.add_edge("validate_evidence_and_export", END)
    builder.add_edge("needs_input_stop", END)

    return builder.compile(checkpointer=cp, store=mem_store)


def render_graph_mermaid(compiled_graph: Any) -> str:
    """Return a Mermaid diagram of the compiled StateGraph."""
    return compiled_graph.get_graph().draw_mermaid()
