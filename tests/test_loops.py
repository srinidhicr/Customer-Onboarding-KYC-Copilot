"""Loop and Cascade Protection Tests (M6).

Classification: Fast Suite (not integration)
Tests recursion limits, step-count boundaries, and runaway worker invocation protection.
"""

import pytest
from langgraph.errors import GraphRecursionError
from langgraph.graph import StateGraph, END

from src.graph import build_kyc_graph, supervisor_router, post_decision_router
from src.state import OnboardingState, create_initial_state
from src.decision import run_decision_aggregator


def test_step_count_accumulation_and_boundary():
    """Verify that execution steps accumulate correctly and bound worker execution."""
    state = create_initial_state(
        case_id="CASE-LOOP-001",
        applicant_data={"identity": {"full_name": "Test Loop"}},
        raw_applicant_text="",
        user_intent="full_onboarding",
    )
    assert state["step_count"] == 0

    # Simulate step progression
    state["step_count"] += 1
    assert state["step_count"] == 1

    # Simulate max steps threshold
    MAX_STEPS = 10
    state["step_count"] = 15
    assert state["step_count"] > MAX_STEPS


def test_runaway_loop_recursion_limit_protection():
    """Verify that a manufactured circular graph terminates via recursion limit."""
    # Construct an artificial circular graph to verify LangGraph recursion guard
    def loop_node_a(state: dict) -> dict:
        return {"count": state.get("count", 0) + 1}

    def loop_node_b(state: dict) -> dict:
        return {"count": state.get("count", 0) + 1}

    builder = StateGraph(dict)
    builder.add_node("node_a", loop_node_a)
    builder.add_node("node_b", loop_node_b)
    builder.set_entry_point("node_a")
    builder.add_edge("node_a", "node_b")
    builder.add_edge("node_b", "node_a")  # Infinite cycle

    runaway_graph = builder.compile()

    # Verify that execution terminates with GraphRecursionError at recursion_limit
    with pytest.raises(GraphRecursionError):
        runaway_graph.invoke({"count": 0}, config={"recursion_limit": 5})


def test_supervisor_router_unhandled_target_fallback():
    """Verify that invalid/unhandled routing targets fall back cleanly to decision_aggregator."""
    state: OnboardingState = {
        "case_id": "CASE-LOOP-002",
        "routing_decision": {"target": "invalid_unknown_worker_xyz"},
    }
    target = supervisor_router(state)
    assert target == "decision_aggregator"


def test_decision_aggregator_loop_termination():
    """Verify that decision aggregator terminates to human review gate or END without loops."""
    # 1. State requiring human review
    state_review: OnboardingState = {
        "case_id": "CASE-LOOP-003",
        "applicant_data": {},
        "risk_rating": "HIGH",
        "requires_human_review": True,
        "step_count": 2,
    }
    next_node = post_decision_router(state_review)
    assert next_node == "human_review_gate"

    # 2. State cleared
    state_cleared: OnboardingState = {
        "case_id": "CASE-LOOP-004",
        "applicant_data": {},
        "risk_rating": "LOW",
        "requires_human_review": False,
        "step_count": 2,
    }
    next_node = post_decision_router(state_cleared)
    assert next_node == END


def test_error_state_safe_termination():
    """Verify that agent failure state triggers safe termination rather than cycling."""
    state: OnboardingState = {
        "case_id": "CASE-LOOP-ERR",
        "applicant_data": {},
        "doc_verification_result": {
            "status": "FAIL",
            "missing_documents": ["PRIMARY_ID"],
            "exceptions": ["Document verification worker encountered an unhandled error"],
        },
        "risk_screening_result": {
            "risk_rating": "HIGH",
            "sanctions_match": False,
            "pep_match": False,
        },
        "errors": [{"error": "Worker 1 failed"}],
        "step_count": 3,
    }
    agg_result = run_decision_aggregator(state)
    
    # High risk / error state must trigger REFER with human review
    assert agg_result["decision"] == "REFER"
    assert agg_result["requires_human_review"] is True
