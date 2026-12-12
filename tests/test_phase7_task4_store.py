"""Phase 7 Task 4 tests: LangGraph Store user preferences and namespace isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from tests.test_phase5_api import FakeApiModel, _mock_client

from talentscout.api import create_app
from talentscout.config import Settings
from talentscout.graph import build_graph
from talentscout.nodes.intake import intake_node, load_user_preferences, save_user_preferences
from talentscout.schemas import UserPreferences, WorkMode
from talentscout.state import create_initial_state


def test_store_preferences_persist_across_runs_and_isolate_users() -> None:
    store = InMemoryStore()
    save_user_preferences(
        store,
        "user-alice",
        UserPreferences(
            currency="EUR",
            default_work_mode=WorkMode.REMOTE,
            preferred_location="Berlin",
        ),
    )
    save_user_preferences(
        store,
        "user-bob",
        UserPreferences(
            currency="GBP",
            default_work_mode=WorkMode.HYBRID,
            preferred_location="London",
        ),
    )

    assert load_user_preferences(store, "user-alice").currency == "EUR"  # type: ignore[union-attr]
    assert load_user_preferences(store, "user-bob").currency == "GBP"  # type: ignore[union-attr]
    assert load_user_preferences(store, "user-unknown") is None

    # Run 1 for Alice without explicit overrides applies her stored preferences.
    s1 = create_initial_state("Data Analyst", run_id="r1", user_id="user-alice")
    out1 = intake_node(s1, store=store)
    assert out1["request"]["currency"] == "EUR"
    assert out1["request"]["work_mode"] == "remote"
    assert out1["request"]["city"] == "Berlin"

    # Run 2 for Alice WITH explicit constraints MUST override stored preferences.
    s2 = create_initial_state(
        "Data Analyst, Bangalore",
        run_id="r2",
        user_id="user-alice",
        structured_overrides={
            "city": "Bangalore",
            "currency": "INR",
            "work_mode": "onsite",
        },
    )
    out2 = intake_node(s2, store=store)
    assert out2["request"]["currency"] == "INR"
    assert out2["request"]["work_mode"] == "onsite"
    assert out2["request"]["city"] == "Bangalore"


def test_api_preferences_and_cross_run_graph_retention() -> None:
    app = create_app(
        model_factory=lambda _: FakeApiModel(),
        search_client=_mock_client(),
        settings=Settings(min_relevant=2, max_broadenings=0, max_round_calls=1, max_api_calls=2),
    )
    client = TestClient(app)

    put_res = client.put(
        "/preferences",
        json={
            "user_id": "csm-1",
            "preferences": {
                "currency": "USD",
                "default_work_mode": "remote",
                "preferred_location": "Austin",
            },
        },
    )
    assert put_res.status_code == 200
    assert client.get("/preferences?user_id=csm-1").json()["currency"] == "USD"
    assert client.get("/preferences?user_id=csm-other").json()["currency"] is None

    run_res = client.post(
        "/runs",
        json={"raw_request": "Data Analyst, Austin", "user_id": "csm-1"},
    )
    assert run_res.status_code == 200
    assert any("Applied saved preference" in a for a in run_res.json()["assumptions"])


def test_graph_separates_checkpointer_and_store() -> None:
    store = InMemoryStore()
    save_user_preferences(store, "u1", UserPreferences(currency="CAD"))
    cp = InMemorySaver()
    graph = build_graph(
        FakeApiModel(),
        checkpointer=cp,
        store=store,
        settings=Settings(min_relevant=2, max_broadenings=0, max_round_calls=1, max_api_calls=2),
        search_client=_mock_client(),
    )
    res = graph.invoke(
        create_initial_state("Data Analyst, Austin", run_id="store-sep-1", user_id="u1"),
        {"configurable": {"thread_id": "store-sep-1"}},
    )
    assert res["request"]["currency"] == "CAD"
    assert load_user_preferences(store, "u1").currency == "CAD"  # type: ignore[union-attr]

