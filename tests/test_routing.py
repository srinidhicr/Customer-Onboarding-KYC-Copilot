"""Tests for Supervisor structured routing and conditional edges."""

from src.state import create_initial_state
from src.supervisor import run_supervisor, _fallback_intent_classifier
from src.graph import supervisor_router, post_decision_router


def test_supervisor_routing_full_onboarding():
    """Verify standard onboarding routes to all workers."""
    state = create_initial_state(
        case_id="CASE-ROUTING-001",
        applicant_data={"identity": {"full_name": "Test User"}},
        user_intent="full_onboarding",
    )
    result = run_supervisor(state)
    assert "routing_decision" in result
    decision = result["routing_decision"]
    assert decision["target"] == "all_workers"
    assert decision["intent"] == "full_onboarding"

    # Test graph edge router
    state["routing_decision"] = decision
    targets = supervisor_router(state)
    assert targets == ["document_agent", "risk_agent"]


def test_supervisor_routing_policy_query():
    """Verify policy intent routes to policy_agent."""
    state = create_initial_state(
        case_id="CASE-ROUTING-002",
        applicant_data={},
        user_intent="What is the policy regarding utility bill dates?",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "policy_agent"

    state["routing_decision"] = result["routing_decision"]
    assert supervisor_router(state) == "policy_agent"


def test_supervisor_routing_risk_screening():
    """Verify risk intent routes to risk_agent."""
    state = create_initial_state(
        case_id="CASE-ROUTING-003",
        applicant_data={},
        user_intent="risk_screening",
        raw_applicant_text="Check sanctions watchlist",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "risk_agent"

    state["routing_decision"] = result["routing_decision"]
    assert supervisor_router(state) == "risk_agent"


def test_supervisor_routing_document_verification():
    """Verify document verification intent routes to document_agent."""
    state = create_initial_state(
        case_id="CASE-ROUTING-004",
        applicant_data={},
        user_intent="document_verification",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "document_agent"

    state["routing_decision"] = result["routing_decision"]
    assert supervisor_router(state) == "document_agent"


def test_post_decision_router():
    """Verify post-decision conditional routing."""
    # Case with human review required
    state_review = {"requires_human_review": True}
    assert post_decision_router(state_review) == "human_review_gate"

    # Case cleared
    state_clear = {"requires_human_review": False}
    assert post_decision_router(state_clear) == "__end__"
