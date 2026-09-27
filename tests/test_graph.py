"""End-to-end tests for the KYC Multi-Agent LangGraph workflow."""

import json
from pathlib import Path
import pytest
from src.state import create_initial_state
from src.graph import build_kyc_graph

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_case(case_name: str) -> dict:
    case_path = BASE_DIR / "data" / case_name
    with open(case_path, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.mark.integration
def test_graph_e2e_accept():
    """Verify graph execution on clean case leads to ACCEPT."""
    case_data = _load_case("sample_case.json")
    initial_state = create_initial_state(
        case_id=case_data["case_id"],
        applicant_data=case_data["applicant_data"],
        raw_applicant_text=case_data["raw_applicant_text"],
        user_intent=case_data["user_intent"],
    )

    graph = build_kyc_graph()
    final_state = graph.invoke(initial_state)

    assert final_state["decision"] == "ACCEPT"
    assert final_state["requires_human_review"] is False
    assert final_state["doc_verification_result"]["status"] == "PASS"
    assert final_state["risk_screening_result"]["risk_rating"] == "LOW"
    assert final_state["step_count"] >= 3


@pytest.mark.integration
def test_graph_e2e_request_more():
    """Verify graph execution on case with missing documents leads to REQUEST_MORE."""
    case_data = _load_case("case_missing_docs.json")
    initial_state = create_initial_state(
        case_id=case_data["case_id"],
        applicant_data=case_data["applicant_data"],
        raw_applicant_text=case_data["raw_applicant_text"],
        user_intent=case_data["user_intent"],
    )

    graph = build_kyc_graph()
    final_state = graph.invoke(initial_state)

    assert final_state["decision"] == "REQUEST_MORE"
    assert final_state["requires_human_review"] is False
    assert "PROOF_OF_ADDRESS" in final_state["doc_verification_result"]["missing_documents"]


@pytest.mark.integration
def test_graph_e2e_refer_pep():
    """Verify graph execution on PEP hit leads to REFER and human review."""
    case_data = _load_case("case_pep_risk.json")
    initial_state = create_initial_state(
        case_id=case_data["case_id"],
        applicant_data=case_data["applicant_data"],
        raw_applicant_text=case_data["raw_applicant_text"],
        user_intent=case_data["user_intent"],
    )

    graph = build_kyc_graph()
    final_state = graph.invoke(initial_state)

    assert final_state["decision"] == "REFER"
    assert final_state["requires_human_review"] is True
    assert final_state["human_review_status"] == "PENDING_COMPLIANCE_OFFICER_SIGNOFF"


@pytest.mark.integration
def test_graph_e2e_refer_sanctions():
    """Verify graph execution on Sanctions hit leads to REFER and human review."""
    case_data = _load_case("case_sanctions_risk.json")
    initial_state = create_initial_state(
        case_id=case_data["case_id"],
        applicant_data=case_data["applicant_data"],
        raw_applicant_text=case_data["raw_applicant_text"],
        user_intent=case_data["user_intent"],
    )

    graph = build_kyc_graph()
    final_state = graph.invoke(initial_state)

    assert final_state["decision"] == "REFER"
    assert final_state["requires_human_review"] is True
    assert final_state["risk_screening_result"]["sanctions_match"] is True


@pytest.mark.integration
def test_graph_e2e_policy_intent():
    """Verify policy question routes through policy agent."""
    initial_state = create_initial_state(
        case_id="CASE-POL-QUERY",
        applicant_data={},
        user_intent="What is the KYC policy regarding unexpired passport requirement?",
    )

    graph = build_kyc_graph()
    final_state = graph.invoke(initial_state)

    assert final_state["routing_decision"]["target"] == "policy_agent"
    assert final_state["policy_result"] is not None
    assert len(final_state["policy_citations"]) > 0
