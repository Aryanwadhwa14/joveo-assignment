"""Thin FastAPI adapter over the TalentScout LangGraph service."""

from __future__ import annotations

import os
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any, Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command
from pydantic import BaseModel, Field

from talentscout.config import Settings
from talentscout.graph import build_graph
from talentscout.models import GeminiScoutModel, ScoutModelProtocol
from talentscout.nodes.intake import load_user_preferences, save_user_preferences
from talentscout.renderers.markdown import render_brief_markdown
from talentscout.schemas import (
    MarketBrief,
    MarketMetrics,
    Question,
    RunStatus,
    RunWarning,
    SearchAttempt,
    SearchPlan,
    UserPreferences,
)
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


class StartRunRequest(BaseModel):
    raw_request: str = Field(min_length=2, max_length=400)
    structured_overrides: dict[str, Any] | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)
    require_plan_approval: bool = False
    user_id: str | None = Field(default=None, max_length=64)


class SavePreferencesRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    preferences: UserPreferences


class ResumeRunRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)
    plan_decision: dict[str, Any] | None = None
    interrupt_id: str | None = Field(default=None, max_length=128)
    revision: int = Field(ge=0)
    cancelled: bool = False


class RunEnvelope(BaseModel):
    thread_id: str
    status: RunStatus
    phase: str
    interrupt_id: str | None = None
    interrupt_type: Literal["clarification", "plan_approval"] | None = None
    revision: int
    questions: list[Question] = Field(default_factory=list)
    search_plan: SearchPlan | None = None
    warnings: list[RunWarning] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    metrics: MarketMetrics | None = None
    brief: MarketBrief | None = None
    search_history: list[SearchAttempt] = Field(default_factory=list)


class _ThreadRecord:
    def __init__(self, thread_id: str) -> None:
        self.thread_id = thread_id
        self.lock = threading.Lock()
        self.revision = 0
        self.interrupt_id: str | None = None
        self.last_envelope: RunEnvelope | None = None


def _derive_phase(state: dict[str, Any], has_interrupt: bool) -> str:
    if has_interrupt:
        return "clarify"
    status = state.get("status")
    if status in (RunStatus.COMPLETE.value, RunStatus.PARTIAL.value, RunStatus.FAILED.value):
        return status
    if status in (RunStatus.NEEDS_INPUT.value, RunStatus.CANCELLED.value):
        return status
    if state.get("brief"):
        return "brief"
    if state.get("aggregate"):
        return "analyze"
    if state.get("search_history"):
        return "gather"
    return "intake"


def _envelope_from_result(
    thread_id: str,
    result: dict[str, Any],
    record: _ThreadRecord,
) -> RunEnvelope:
    interrupts = result.get("__interrupt__")
    has_interrupt = bool(interrupts)
    questions: list[Question] = []
    interrupt_type: Literal["clarification", "plan_approval"] | None = None
    search_plan = (
        SearchPlan.model_validate(result["search_plan"]) if result.get("search_plan") else None
    )

    if has_interrupt:
        payload = interrupts[0].value
        if isinstance(payload, dict) and payload.get("type") == "plan_approval":
            interrupt_type = "plan_approval"
            if payload.get("search_plan"):
                search_plan = SearchPlan.model_validate(payload["search_plan"])
        else:
            interrupt_type = "clarification"
            questions = [Question.model_validate(q) for q in payload.get("questions", [])]
        record.interrupt_id = str(uuid4())
        status = RunStatus.AWAITING_INPUT
    else:
        record.interrupt_id = None
        status = RunStatus(result.get("status", RunStatus.RUNNING.value))

    metrics = MarketMetrics.model_validate(result["aggregate"]) if result.get("aggregate") else None
    brief = MarketBrief.model_validate(result["brief"]) if result.get("brief") else None
    warnings = [RunWarning.model_validate(w) for w in result.get("warnings", [])]
    searches = [SearchAttempt.model_validate(s) for s in result.get("search_history", [])]

    envelope = RunEnvelope(
        thread_id=thread_id,
        status=status,
        phase=_derive_phase(result, has_interrupt),
        interrupt_id=record.interrupt_id,
        interrupt_type=interrupt_type,
        revision=record.revision,
        questions=questions,
        search_plan=search_plan,
        warnings=warnings,
        assumptions=list(result.get("assumptions", [])),
        metrics=metrics,
        brief=brief,
        search_history=searches,
    )
    record.last_envelope = envelope
    return envelope


class _SlidingWindowLimiter:
    """Thread-safe per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int = 60) -> None:
        self._max = max(1, max_requests)
        self._window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            cutoff = now - self._window
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= self._max:
                return False
            q.append(now)
            return True


def create_app(
    *,
    model_factory: Callable[[Settings], ScoutModelProtocol] | None = None,
    search_client: AdzunaClient | None = None,
    settings: Settings | None = None,
    rate_limit_per_min: int | None = None,
    max_concurrent_runs: int | None = None,
) -> FastAPI:
    """Create the FastAPI app backed by a single compiled StateGraph + InMemorySaver."""
    cfg = settings or Settings.from_env()
    model = model_factory(cfg) if model_factory else GeminiScoutModel(cfg.llm_model)
    checkpointer = InMemorySaver()
    store = InMemoryStore()
    graph = build_graph(
        model,
        checkpointer=checkpointer,
        store=store,
        settings=cfg,
        search_client=search_client,
    )

    records: dict[str, _ThreadRecord] = {}
    idempotency_map: dict[str, str] = {}
    registry_lock = threading.Lock()
    limit_rpm = (
        rate_limit_per_min
        if rate_limit_per_min is not None
        else int(os.getenv("TALENT_SCOUT_RATE_LIMIT_PER_MIN", "20"))
    )
    max_conc = (
        max_concurrent_runs
        if max_concurrent_runs is not None
        else int(os.getenv("TALENT_SCOUT_MAX_CONCURRENT_RUNS", "4"))
    )
    limiter = _SlidingWindowLimiter(limit_rpm)
    run_semaphore = threading.Semaphore(max(1, max_conc))

    app = FastAPI(title="TalentScout AI API", version="0.1.0")
    cors_origins = [
        o.strip()
        for o in os.getenv(
            "TALENT_SCOUT_CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        ).split(",")
        if o.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/preferences", response_model=UserPreferences)
    def get_preferences(user_id: str = Query(min_length=1, max_length=64)) -> UserPreferences:
        return load_user_preferences(store, user_id) or UserPreferences()

    @app.put("/preferences", response_model=UserPreferences)
    def put_preferences(body: SavePreferencesRequest) -> UserPreferences:
        return save_user_preferences(store, body.user_id, body.preferences)

    def _enforce_rate_limit(req: Request) -> None:
        client_host = req.client.host if req.client else "unknown"
        if not limiter.allow(client_host):
            raise HTTPException(
                status_code=429,
                detail="Rate limit exceeded; please retry after a short pause.",
            )

    @app.post("/runs", response_model=RunEnvelope)
    def start_run(body: StartRunRequest, request: Request) -> RunEnvelope:
        _enforce_rate_limit(request)
        with registry_lock:
            if body.idempotency_key and body.idempotency_key in idempotency_map:
                existing_id = idempotency_map[body.idempotency_key]
                existing_rec = records.get(existing_id)
                if existing_rec and existing_rec.last_envelope:
                    return existing_rec.last_envelope

        if not run_semaphore.acquire(blocking=False):
            raise HTTPException(
                status_code=429,
                detail="Server busy processing concurrent research runs; try again shortly.",
            )
        try:
            with registry_lock:
                if body.idempotency_key and body.idempotency_key in idempotency_map:
                    existing_id = idempotency_map[body.idempotency_key]
                    existing_rec = records.get(existing_id)
                    if existing_rec and existing_rec.last_envelope:
                        return existing_rec.last_envelope

                thread_id = str(uuid4())
                rec = _ThreadRecord(thread_id)
                records[thread_id] = rec
                if body.idempotency_key:
                    idempotency_map[body.idempotency_key] = thread_id

            with rec.lock:
                initial = create_initial_state(
                    body.raw_request,
                    run_id=thread_id,
                    structured_overrides=body.structured_overrides,
                    require_plan_approval=body.require_plan_approval,
                    user_id=body.user_id,
                )
                result = graph.invoke(initial, {"configurable": {"thread_id": thread_id}})
                rec.revision += 1
                return _envelope_from_result(thread_id, result, rec)
        finally:
            run_semaphore.release()

    @app.post("/runs/{thread_id}/resume", response_model=RunEnvelope)
    def resume_run(thread_id: str, body: ResumeRunRequest, request: Request) -> RunEnvelope:
        _enforce_rate_limit(request)
        rec = records.get(thread_id)
        if not rec:
            raise HTTPException(
                status_code=404,
                detail=(
                    "Run session not found or expired "
                    "(in-memory checkpoints reset on server restart)."
                ),
            )

        if not run_semaphore.acquire(blocking=False):
            raise HTTPException(
                status_code=429,
                detail="Server busy processing concurrent research runs; try again shortly.",
            )
        try:
            with rec.lock:
                if body.revision != rec.revision:
                    raise HTTPException(
                        status_code=409,
                        detail=(
                            f"Stale revision {body.revision}; "
                            f"current revision is {rec.revision}."
                        ),
                    )
                if rec.interrupt_id is None:
                    raise HTTPException(
                        status_code=409,
                        detail="Run is not awaiting clarification input.",
                    )
                if body.interrupt_id and body.interrupt_id != rec.interrupt_id:
                    raise HTTPException(status_code=409, detail="Stale or mismatched interrupt_id.")

                if body.cancelled:
                    resume_payload: dict[str, Any] = {"cancelled": True}
                elif body.plan_decision is not None:
                    resume_payload = dict(body.plan_decision)
                else:
                    resume_payload = dict(body.answers)
                result = graph.invoke(
                    Command(resume=resume_payload),
                    {"configurable": {"thread_id": thread_id}},
                )
                rec.revision += 1
                return _envelope_from_result(thread_id, result, rec)
        finally:
            run_semaphore.release()

    @app.get("/runs/{thread_id}", response_model=RunEnvelope)
    def get_run(thread_id: str) -> RunEnvelope:
        rec = records.get(thread_id)
        if not rec or not rec.last_envelope:
            raise HTTPException(
                status_code=404,
                detail="Run session not found or expired.",
            )
        return rec.last_envelope

    @app.get("/runs/{thread_id}/export")
    def export_run(
        thread_id: str,
        format: Literal["json", "markdown"] = Query(default="json"),
    ) -> Any:
        rec = records.get(thread_id)
        if not rec or not rec.last_envelope:
            raise HTTPException(status_code=404, detail="Run session not found or expired.")
        brief = rec.last_envelope.brief
        if brief is None:
            raise HTTPException(status_code=409, detail="Brief is not available yet for this run.")
        if format == "markdown":
            return PlainTextResponse(
                render_brief_markdown(brief),
                media_type="text/markdown; charset=utf-8",
            )
        return brief

    return app


def get_default_app() -> FastAPI:
    return create_app()
