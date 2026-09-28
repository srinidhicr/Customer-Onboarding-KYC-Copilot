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


def test_supervisor_routing_ambiguous_intent():
    """Verify ambiguous intent routes to clarification / decision_aggregator."""
    decision = _fallback_intent_classifier(
        user_intent="hello, I need general info",
        applicant_data={},
        raw_text="Random general note",
    )
    # Ambiguous intent without document or risk keywords defaults to policy or full_onboarding/clarification
    assert decision.target in ["policy_agent", "decision_aggregator", "all_workers"]


def test_supervisor_routing_empty_intent_fallback():
    """Verify empty intent falls back cleanly to all_workers onboarding."""
    decision = _fallback_intent_classifier(
        user_intent="",
        applicant_data={"identity": {"full_name": "Test User"}},
        raw_text="",
    )
    assert decision.target == "all_workers"
    assert decision.intent == "full_onboarding"


def test_supervisor_router_direct_human_review():
    """Verify routing decision target 'human_review' routes directly to human_review_gate."""
    state = {"routing_decision": {"target": "human_review"}}
    assert supervisor_router(state) == "human_review_gate"


def test_supervisor_router_unknown_target_fallback():
    """Verify unknown routing target defaults to decision_aggregator."""
    state = {"routing_decision": {"target": "non_existent_worker"}}
    assert supervisor_router(state) == "decision_aggregator"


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


def test_supervisor_full_onboarding_overrides_gemini_human_review():
    """Verify full_onboarding invariant forces all_workers even if LLM returns human_review."""
    from unittest.mock import patch, MagicMock
    from src.state import SupervisorDecision

    state = create_initial_state(
        case_id="CASE-MOCK-001",
        applicant_data={"identity": {"full_name": "Test User"}},
        raw_applicant_text="Standard onboarding",
        user_intent="full_onboarding",
    )
    mock_decision = SupervisorDecision(
        intent="full_onboarding",
        target="human_review",
        reason="LLM erroneously decided human review",
        confidence=0.8,
    )
    with patch("langchain_google_genai.ChatGoogleGenerativeAI") as mock_llm_cls:
        mock_instance = MagicMock()
        mock_structured = MagicMock()
        mock_structured.invoke.return_value = mock_decision
        mock_instance.with_structured_output.return_value = mock_structured
        mock_llm_cls.return_value = mock_instance

        with patch.object(settings, "GEMINI_API_KEY", "mock-key"):
            result = run_supervisor(state)
            assert result["routing_decision"]["target"] == "all_workers"


def test_supervisor_explicit_escalation_routes_to_human_review(monkeypatch):
    """Verify explicit human/escalation intent targets human_review."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    state = create_initial_state(
        case_id="CASE-MOCK-002",
        applicant_data={},
        raw_applicant_text="I demand to speak to a compliance officer",
        user_intent="escalation",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "human_review"


def test_supervisor_policy_query_routes_to_policy_agent(monkeypatch):
    """Verify policy intent targets policy_agent."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    state = create_initial_state(
        case_id="CASE-MOCK-003",
        applicant_data={},
        raw_applicant_text="What are the ID requirements?",
        user_intent="policy_query",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "policy_agent"


def test_supervisor_risk_screening_routes_to_risk_agent(monkeypatch):
    """Verify risk screening intent targets risk_agent."""
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    state = create_initial_state(
        case_id="CASE-MOCK-004",
        applicant_data={},
        raw_applicant_text="Check sanctions watchlist",
        user_intent="risk_screening",
    )
    result = run_supervisor(state)
    assert result["routing_decision"]["target"] == "risk_agent"


