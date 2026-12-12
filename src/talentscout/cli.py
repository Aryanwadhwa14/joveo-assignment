"""CLI entry point for TalentScout AI (Phase 1 skeleton)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool
from langgraph.types import Command

from talentscout.config import Settings
from talentscout.graph import build_graph, render_graph_mermaid
from talentscout.models import GeminiScoutModel, ScoutModelProtocol
from talentscout.renderers.markdown import render_brief_markdown
from talentscout.schemas import (
    ClarificationDecision,
    ClarificationTurn,
    HiringRequest,
    MarketBrief,
    MarketMetrics,
    Posting,
    PostingExtraction,
    Question,
    RelevanceDecision,
    SearchArgs,
    SearchPlan,
)
from talentscout.services.briefing import build_degraded_brief
from talentscout.state import create_initial_state


class _DemoOfflineModel:
    """Deterministic offline model for --offline-demo CLI verification without API keys."""

    def assess_request(
        self,
        raw_request: str,
        current_request: HiringRequest,
        history: list[ClarificationTurn],
    ) -> ClarificationDecision:
        if not history and "engineer" in raw_request.lower() and "data" not in raw_request.lower():
            return ClarificationDecision(
                is_clear=False,
                reason="Role 'Engineer' is generic and location 'Texas' spans multiple metros.",
                extracted_request=current_request.model_copy(
                    update={
                        "role": "Engineer",
                        "region": "Texas",
                        "country": "United States",
                        "country_code": "us",
                    }
                ),
                questions=[
                    Question(
                        id="q_role",
                        prompt="Which engineering specialization should we target?",
                        field="role",
                        choices=["Software Engineer", "Data Engineer", "DevOps Engineer"],
                    ),
                    Question(
                        id="q_city",
                        prompt="Which city in Texas (or statewide)?",
                        field="city",
                        choices=["Austin", "Dallas", "Houston", "Texas (statewide)"],
                    ),
                ],
            )

        merged_role = current_request.role or "Data Analyst"
        merged_city = current_request.city or (
            "Bangalore" if "bangalore" in raw_request.lower() else "Austin"
        )
        for turn in history:
            if turn.answers.get("q_role"):
                merged_role = turn.answers["q_role"]
            if turn.answers.get("q_city"):
                merged_city = turn.answers["q_city"]

        return ClarificationDecision(
            is_clear=True,
            reason="Specific role and geography identified.",
            extracted_request=current_request.model_copy(
                update={
                    "role": merged_role,
                    "city": merged_city,
                    "country_code": current_request.country_code
                    or ("in" if merged_city.lower() == "bangalore" else "us"),
                }
            ),
        )

    def plan_search(self, request: HiringRequest, settings: Settings) -> SearchPlan:
        location = (
            ", ".join(p for p in (request.city, request.region, request.country) if p)
            or "United States"
        )
        return SearchPlan(
            variants=[request.role, f"Senior {request.role}"][:2],
            location=location,
            country_code=request.country_code or "us",
            date_window_days=settings.search_window_days,
            target_sample=settings.target_ads,
            sufficiency_threshold=settings.min_relevant,
            immutable_constraints=request.explicit_constraints,
        )

    def decide_search_call(
        self,
        search_tool: BaseTool,
        plan: SearchPlan,
        candidate_args: list[SearchArgs],
        history_summary: list[dict[str, Any]],
    ) -> AIMessage:
        first = candidate_args[0]
        return AIMessage(
            content="",
            tool_calls=[
                {
                    "name": search_tool.name,
                    "args": first.model_dump(mode="json"),
                    "id": f"demo_call_{len(history_summary) + 1}",
                    "type": "tool_call",
                }
            ],
        )

    def classify_relevance(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[RelevanceDecision]:
        return [
            RelevanceDecision(
                posting_id=p.canonical_id,
                label="relevant",
                reason="Offline demo match.",
                scope_match=True,
            )
            for p in postings
        ]

    def extract_batch(
        self,
        request: HiringRequest,
        postings: list[Posting],
    ) -> list[PostingExtraction]:
        return [PostingExtraction(posting_id=p.canonical_id) for p in postings]

    def generate_brief(
        self,
        request: HiringRequest,
        metrics: MarketMetrics,
        *,
        validation_errors: list[str] | None = None,
    ) -> MarketBrief:
        return build_degraded_brief(
            metrics,
            request,
            {"started_at": "", "search_history": [], "assumptions": [], "warnings": []},
            is_degraded=False,
        )


def run_interactive(
    raw_request: str,
    model: ScoutModelProtocol,
    *,
    settings: Settings | None = None,
    require_plan_approval: bool = False,
) -> dict[str, Any]:
    """Run the graph interactively, handling interrupt() and Command(resume=...) on one thread."""
    cfg = settings or Settings.from_env()
    graph = build_graph(model, settings=cfg)
    initial = create_initial_state(raw_request, require_plan_approval=require_plan_approval)
    config = {"configurable": {"thread_id": initial["run_id"]}}

    result = graph.invoke(initial, config)
    while "__interrupt__" in result:
        payload = result["__interrupt__"][0].value
        if isinstance(payload, dict) and payload.get("type") == "plan_approval":
            plan = payload["search_plan"]
            print(
                f"\nSearch plan proposed: variants={plan['variants']}, "
                f"location={plan['location']}, window={plan['date_window_days']}d"
            )
            try:
                choice = input("Approve plan? [approve / edit / cancel]: ").strip().lower()
                if choice == "cancel":
                    result = graph.invoke(Command(resume={"action": "cancel"}), config)
                    break
                if choice == "edit":
                    raw_v = input("  Comma-separated title variants (blank=keep): ").strip()
                    raw_w = input("  Date window days 1-90 (blank=keep): ").strip()
                    edit_payload: dict[str, Any] = {"action": "edit"}
                    if raw_v:
                        edit_payload["variants"] = [
                            v.strip() for v in raw_v.split(",") if v.strip()
                        ]
                    if raw_w:
                        edit_payload["date_window_days"] = int(raw_w)
                    result = graph.invoke(Command(resume=edit_payload), config)
                    continue
                result = graph.invoke(Command(resume={"action": "approve"}), config)
            except (KeyboardInterrupt, EOFError):
                print("\nCancelling run...")
                result = graph.invoke(Command(resume={"cancelled": True}), config)
                break
            continue

        if isinstance(payload, dict) and payload.get("type") == "plan_approval":
            plan = payload["search_plan"]
            print(
                f"\nSearch plan proposed: variants={plan['variants']}, "
                f"location={plan['location']}, window={plan['date_window_days']}d"
            )
            try:
                choice = input("Approve plan? [approve / edit / cancel]: ").strip().lower()
                if choice == "cancel":
                    result = graph.invoke(Command(resume={"action": "cancel"}), config)
                    break
                if choice == "edit":
                    raw_v = input("  Comma-separated title variants (blank=keep): ").strip()
                    raw_w = input("  Date window days 1-90 (blank=keep): ").strip()
                    edit_payload: dict[str, Any] = {"action": "edit"}
                    if raw_v:
                        edit_payload["variants"] = [
                            v.strip() for v in raw_v.split(",") if v.strip()
                        ]
                    if raw_w:
                        edit_payload["date_window_days"] = int(raw_w)
                    result = graph.invoke(Command(resume=edit_payload), config)
                    continue
                result = graph.invoke(Command(resume={"action": "approve"}), config)
            except (KeyboardInterrupt, EOFError):
                print("\nCancelling run...")
                result = graph.invoke(Command(resume={"cancelled": True}), config)
                break
            continue

        print(f"\nClarification needed (round {payload['round']}):")
        answers: dict[str, str] = {}
        try:
            for q in payload["questions"]:
                choices = f" [{', '.join(q['choices'])}]" if q.get("choices") else ""
                ans = input(f"  - {q['prompt']}{choices}: ").strip()
                answers[q["id"]] = ans
        except (KeyboardInterrupt, EOFError):
            print("\nCancelling run...")
            result = graph.invoke(Command(resume={"cancelled": True}), config)
            break
        result = graph.invoke(Command(resume=answers), config)

    return result


def save_run_artifacts(result: dict[str, Any], output_dir: Path) -> None:
    """Save validated brief.json, brief.md, questions.json, and run_metadata.json."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if result.get("brief"):
        brief = MarketBrief.model_validate(result["brief"])
        (output_dir / "brief.json").write_text(
            brief.model_dump_json(indent=2),
            encoding="utf-8",
        )
        (output_dir / "brief.md").write_text(
            render_brief_markdown(brief),
            encoding="utf-8",
        )
    (output_dir / "questions.json").write_text(
        json.dumps(result.get("clarification_history", []), indent=2),
        encoding="utf-8",
    )
    metadata = {
        "run_id": result.get("run_id"),
        "status": result.get("status"),
        "started_at": result.get("started_at"),
        "raw_request": result.get("raw_request"),
        "request": result.get("request"),
        "clarification_round": result.get("clarification_round"),
        "broadening_count": result.get("broadening_count"),
        "api_call_count": result.get("api_call_count"),
        "search_history": result.get("search_history", []),
        "assumptions": result.get("assumptions", []),
        "warnings": result.get("warnings", []),
    }
    (output_dir / "run_metadata.json").write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="TalentScout AI CLI")
    parser.add_argument("--query", "-q", type=str, help="Free-text hiring request")
    parser.add_argument(
        "--visualize", action="store_true", help="Print Mermaid graph diagram and exit"
    )
    parser.add_argument(
        "--output-dir",
        "-o",
        type=Path,
        help=(
            "Optional directory to save brief.json, brief.md, questions.json, and run_metadata.json"
        ),
    )
    parser.add_argument(
        "--approve-plan",
        action="store_true",
        help="Pause for interactive search-plan approval before gathering",
    )
    parser.add_argument(
        "--offline-demo",
        action="store_true",
        help="Use offline deterministic demo model instead of Gemini (for Phase 1 testing)",
    )
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    model: ScoutModelProtocol = (
        _DemoOfflineModel() if args.offline_demo else GeminiScoutModel(settings.llm_model)
    )

    if args.visualize:
        graph = build_graph(model, settings=settings)
        print(render_graph_mermaid(graph))
        return 0

    if not args.query:
        parser.error("--query is required unless --visualize is specified.")

    result = run_interactive(
        args.query, model, settings=settings, require_plan_approval=args.approve_plan
    )
    if args.output_dir:
        save_run_artifacts(result, args.output_dir)
    safe_summary = {
        "run_id": result["run_id"],
        "status": result["status"],
        "request": result["request"],
        "clarification_round": result["clarification_round"],
        "search_plan": result["search_plan"],
        "warnings": result["warnings"],
        "assumptions": result["assumptions"],
    }
    print(json.dumps(safe_summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
