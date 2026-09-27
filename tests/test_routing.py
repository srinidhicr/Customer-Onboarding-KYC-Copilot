"""Tests for Supervisor structured routing and conditional edges."""

import pytest
from src.config import settings
from src.state import create_initial_state
from src.supervisor import run_supervisor, _fallback_intent_classifier
from src.graph import supervisor_router, post_decision_router


def test_supervisor_routing_full_onboarding():
    """Verify standard onboarding routes to all workers (fast contract test)."""
    decision = _fallback_intent_classifier(
        user_intent="full_onboarding",
        applicant_data={"identity": {"full_name": "Test User"}},
        raw_text="",
    )
    assert decision.target == "all_workers"
    assert decision.intent == "full_onboarding"

    # Test graph edge router
    state = {"routing_decision": decision.model_dump()}
    targets = supervisor_router(state)
    assert targets == ["document_agent", "risk_agent"]


def test_supervisor_routing_policy_query():
    """Verify policy intent routes to policy_agent (fast contract test)."""
    decision = _fallback_intent_classifier(
        user_intent="What is the policy regarding utility bill dates?",
        applicant_data={},
        raw_text="",
    )
    assert decision.target == "policy_agent"
    assert decision.intent == "policy_query"

    state = {"routing_decision": decision.model_dump()}
    assert supervisor_router(state) == "policy_agent"


def test_supervisor_routing_risk_screening():
    """Verify risk intent routes to risk_agent (fast contract test)."""
    decision = _fallback_intent_classifier(
        user_intent="risk_screening",
        applicant_data={},
        raw_text="Check sanctions watchlist",
    )
    assert decision.target == "risk_agent"
    assert decision.intent == "risk_screening"

    state = {"routing_decision": decision.model_dump()}
    assert supervisor_router(state) == "risk_agent"


def test_supervisor_routing_document_verification():
    """Verify document verification intent routes to document_agent (fast contract test)."""
    decision = _fallback_intent_classifier(
        user_intent="document_verification",
        applicant_data={},
        raw_text="",
    )
    assert decision.target == "document_agent"
    assert decision.intent == "document_verification"

    state = {"routing_decision": decision.model_dump()}
    assert supervisor_router(state) == "document_agent"


def test_post_decision_router():
    """Verify post-decision conditional routing."""
    # Case with human review required
    state_review = {"requires_human_review": True}
    assert post_decision_router(state_review) == "human_review_gate"

    # Case cleared
    state_clear = {"requires_human_review": False}
    assert post_decision_router(state_clear) == "__end__"


@pytest.mark.integration
def test_supervisor_gemini_live_structured_routing():
    """Verify live Gemini supervisor structured routing with real LLM invocation."""
    state = create_initial_state(
        case_id="CASE-GEMINI-ROUTE-01",
        applicant_data={"identity": {"full_name": "Test User", "country": "GBR"}},
        raw_applicant_text="",
        user_intent="full_onboarding",
    )
    result = run_supervisor(state)
    assert "routing_decision" in result
    decision = result["routing_decision"]
    assert "target" in decision
    assert "intent" in decision
    assert decision["target"] in ["all_workers", "document_agent", "risk_agent", "policy_agent"]
