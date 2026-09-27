"""Tests for Deterministic Decision Aggregator and Human Review Gate."""

from src.state import create_initial_state
from src.decision import run_decision_aggregator, run_human_review_gate


def test_aggregator_accept_clear_case():
    """Verify clean case yields deterministic ACCEPT."""
    state = create_initial_state(
        case_id="CASE-DEC-001",
        applicant_data={},
    )
    state["doc_verification_result"] = {
        "status": "PASS",
        "missing_documents": [],
        "exceptions": [],
    }
    state["risk_screening_result"] = {
        "pep_match": False,
        "sanctions_match": False,
        "risk_rating": "LOW",
    }

    result = run_decision_aggregator(state)
    assert result["decision"] == "ACCEPT"
    assert result["requires_human_review"] is False
    assert result["human_review_status"] == "CLEARED"


def test_aggregator_request_more_missing_docs():
    """Verify missing document yields deterministic REQUEST_MORE."""
    state = create_initial_state(
        case_id="CASE-DEC-002",
        applicant_data={},
    )
    state["doc_verification_result"] = {
        "status": "INCOMPLETE",
        "missing_documents": ["PROOF_OF_ADDRESS"],
        "exceptions": [],
    }
    state["risk_screening_result"] = {
        "pep_match": False,
        "sanctions_match": False,
        "risk_rating": "LOW",
    }

    result = run_decision_aggregator(state)
    assert result["decision"] == "REQUEST_MORE"
    assert result["requires_human_review"] is False
    assert any("Missing required onboarding documents" in r for r in result["decision_reasons"])


def test_aggregator_refer_pep_hit():
    """Verify PEP match yields deterministic REFER and requires human review."""
    state = create_initial_state(
        case_id="CASE-DEC-003",
        applicant_data={},
    )
    state["doc_verification_result"] = {
        "status": "PASS",
        "missing_documents": [],
        "exceptions": [],
    }
    state["risk_screening_result"] = {
        "pep_match": True,
        "sanctions_match": False,
        "risk_rating": "HIGH",
    }

    result = run_decision_aggregator(state)
    assert result["decision"] == "REFER"
    assert result["requires_human_review"] is True
    assert result["human_review_status"] == "HUMAN_REVIEW_REQUIRED"


def test_aggregator_refer_sanctions_hit():
    """Verify Sanctions match yields deterministic REFER."""
    state = create_initial_state(
        case_id="CASE-DEC-004",
        applicant_data={},
    )
    state["doc_verification_result"] = {
        "status": "PASS",
        "missing_documents": [],
        "exceptions": [],
    }
    state["risk_screening_result"] = {
        "pep_match": False,
        "sanctions_match": True,
        "risk_rating": "HIGH",
    }

    result = run_decision_aggregator(state)
    assert result["decision"] == "REFER"
    assert result["requires_human_review"] is True


def test_human_review_gate_node():
    """Verify human review gate registers pending status and escalation."""
    state = create_initial_state(
        case_id="CASE-DEC-005",
        applicant_data={},
    )
    state["decision_reasons"] = ["Mandatory referral: PEP Match"]
    gate_result = run_human_review_gate(state)

    assert gate_result["human_review_status"] == "PENDING_COMPLIANCE_OFFICER_SIGNOFF"
    assert len(gate_result["errors"]) > 0
    assert gate_result["errors"][0]["type"] == "HUMAN_REVIEW_ESCALATION"
