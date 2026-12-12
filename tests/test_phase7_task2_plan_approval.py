"""Phase 7 Task 2 tests: second HITL interrupt (search plan approval, edit, cancel)."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from tests.test_phase5_api import FakeApiModel, _mock_client

from talentscout.api import create_app
from talentscout.config import Settings
from talentscout.graph import build_graph
from talentscout.schemas import RunStatus
from talentscout.state import create_initial_state
from talentscout.tools.adzuna import AdzunaClient


def test_plan_approval_interrupt_edit_preserves_city_and_completes() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "count": 1,
                "results": [
                    {
                        "id": "pa-1",
                        "title": "Data Analyst",
                        "company": {"display_name": "Acme"},
                        "location": {"display_name": "Bangalore"},
                        "created": "2026-12-10T00:00:00Z",
                        "description": "Python and SQL.",
                        "redirect_url": "https://www.adzuna.in/details/1",
                        "salary_is_predicted": "0",
                    },
                    {
                        "id": "pa-2",
                        "title": "Analytics Engineer",
                        "company": {"display_name": "Beta"},
                        "location": {"display_name": "Bangalore"},
                        "created": "2026-12-10T00:00:00Z",
                        "description": "Python and SQL.",
                        "redirect_url": "https://www.adzuna.in/details/2",
                        "salary_is_predicted": "0",
                    },
                ],
            },
        )

    client = AdzunaClient(
        app_id="id",
        app_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_fn=lambda _: None,
    )
    settings = Settings(min_relevant=1, max_broadenings=0, max_round_calls=1, max_api_calls=2)
    graph = build_graph(
        FakeApiModel(),
        checkpointer=InMemorySaver(),
        settings=settings,
        search_client=client,
    )
    cfg = {"configurable": {"thread_id": "plan-edit-1"}}
    init = create_initial_state(
        "Data Analyst, Bangalore",
        run_id="plan-edit-1",
        structured_overrides={"role": "Data Analyst", "city": "Bangalore", "country_code": "in"},
        require_plan_approval=True,
    )

    paused = graph.invoke(init, cfg)
    assert "__interrupt__" in paused
    assert paused["__interrupt__"][0].value["type"] == "plan_approval"

    # Attempt to edit location to Mumbai must preserve explicit city Bangalore.
    resumed = graph.invoke(
        Command(
            resume={
                "action": "edit",
                "variants": ["Analytics Engineer"],
                "location": "Mumbai",
                "date_window_days": 45,
            }
        ),
        cfg,
    )
    assert "__interrupt__" not in resumed
    assert resumed["plan_approved"] is True
    assert resumed["search_plan"]["variants"] == ["Analytics Engineer"]
    assert resumed["search_plan"]["date_window_days"] == 45
    assert "Bangalore" in resumed["search_plan"]["location"]
    assert any(w["code"] == "plan_edit_constraint_preserved" for w in resumed["warnings"])
    assert resumed["status"] == RunStatus.COMPLETE.value


def test_plan_approval_cancel_stops_cleanly() -> None:
    graph = build_graph(
        FakeApiModel(),
        checkpointer=InMemorySaver(),
        settings=Settings(min_relevant=1),
        search_client=_mock_client(),
    )
    cfg = {"configurable": {"thread_id": "plan-cancel-1"}}
    init = create_initial_state(
        "Data Analyst, Austin",
        run_id="plan-cancel-1",
        structured_overrides={"role": "Data Analyst", "city": "Austin", "country_code": "us"},
        require_plan_approval=True,
    )
    paused = graph.invoke(init, cfg)
    assert "__interrupt__" in paused
    cancelled = graph.invoke(Command(resume={"action": "cancel"}), cfg)
    assert cancelled["status"] == RunStatus.CANCELLED.value
    assert cancelled["api_call_count"] == 0


def test_api_supports_clarification_then_plan_approval_same_thread() -> None:
    app = create_app(
        model_factory=lambda _: FakeApiModel(),
        search_client=_mock_client(),
        settings=Settings(min_relevant=2, max_broadenings=0, max_round_calls=1, max_api_calls=2),
    )
    client = TestClient(app)

    r1 = client.post(
        "/runs",
        json={"raw_request": "Engineer, Texas", "require_plan_approval": True},
    )
    assert r1.status_code == 200
    env1 = r1.json()
    assert env1["interrupt_type"] == "clarification"

    r2 = client.post(
        f"/runs/{env1['thread_id']}/resume",
        json={
            "answers": {"q_role": "Software Engineer", "q_city": "Austin"},
            "interrupt_id": env1["interrupt_id"],
            "revision": env1["revision"],
        },
    )
    assert r2.status_code == 200
    env2 = r2.json()
    assert env2["status"] == "awaiting_input"
    assert env2["interrupt_type"] == "plan_approval"
    assert env2["search_plan"] is not None

    r3 = client.post(
        f"/runs/{env1['thread_id']}/resume",
        json={
            "plan_decision": {"action": "approve"},
            "interrupt_id": env2["interrupt_id"],
            "revision": env2["revision"],
        },
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "complete"

