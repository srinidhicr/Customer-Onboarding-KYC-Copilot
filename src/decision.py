"""Deterministic Decision Aggregator and Human Review Gate."""

from typing import Any, Dict, List
from src.observability.audit import log_agent_action
from src.state import AggregatorDecision, OnboardingState


def run_decision_aggregator(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Deterministic Decision Aggregator.

    Enforces deterministic KYC business rules without LLM drift:
    - Sanctions / Watchlist hit -> REFER
    - PEP match -> REFER
    - HIGH risk rating -> REFER
    - Missing or invalid required documents -> REQUEST_MORE
    - Verification evidence absent (worker never ran) -> REQUEST_MORE
    - Otherwise -> ACCEPT

    ACCEPT is only reachable when both document verification and risk screening
    produced evidence for this case; an unscreened case is never auto-cleared.
    """
    case_id = state.get("case_id", "UNKNOWN")
    doc_result = state.get("doc_verification_result") or {}
    risk_result = state.get("risk_screening_result") or {}

    sanctions_match = risk_result.get("sanctions_match", False)
    pep_match = risk_result.get("pep_match", False)
    risk_rating = risk_result.get("risk_rating", "LOW")
    doc_status = doc_result.get("status", "PASS")
    missing_docs = doc_result.get("missing_documents", [])
    doc_exceptions = doc_result.get("exceptions", [])

    reasons: List[str] = []
    decision: str
    status: str
    requires_human_review = False

    # 1. Sanctions Check (Highest priority -> REFER)
    if sanctions_match:
        decision = "REFER"
        status = "HUMAN_REVIEW_REQUIRED"
        requires_human_review = True
        reasons.append("Mandatory referral: Applicant matched against synthetic sanctions watchlist.")

    # 2. PEP Match Check (Mandatory review -> REFER)
    elif pep_match:
        decision = "REFER"
        status = "HUMAN_REVIEW_REQUIRED"
        requires_human_review = True
        reasons.append("Mandatory referral: Applicant identified as Politically Exposed Person (PEP).")

    # 3. High Risk Rating Check (High risk -> REFER)
    elif risk_rating == "HIGH":
        decision = "REFER"
        status = "HUMAN_REVIEW_REQUIRED"
        requires_human_review = True
        reasons.append("Mandatory referral: Calculated risk rating is HIGH based on identified risk factors.")

    # 4. Verification Completeness (absent evidence -> never auto-clear)
    elif not doc_result or not risk_result:
        decision = "REQUEST_MORE"
        status = "DOCUMENTS_REQUIRED"
        requires_human_review = False
        if not doc_result:
            reasons.append(
                "Document verification evidence is absent for this request; "
                "identity and address documents must be submitted and verified."
            )
        if not risk_result:
            reasons.append(
                "Risk screening evidence is absent for this request; "
                "the case cannot be cleared without PEP and sanctions screening."
            )

    # 5. Document Checks (Incomplete / Missing -> REQUEST_MORE)
    elif doc_status in ["INCOMPLETE", "FAIL"] or missing_docs:
        decision = "REQUEST_MORE"
        status = "DOCUMENTS_REQUIRED"
        requires_human_review = False
        if missing_docs:
            reasons.append(f"Missing required onboarding documents: {', '.join(missing_docs)}.")
        if doc_exceptions:
            reasons.extend(doc_exceptions)

    # 6. Full Clearance (All checks passed -> ACCEPT)
    else:
        decision = "ACCEPT"
        status = "APPROVED"
        requires_human_review = False
        reasons.append("All primary identity and address documents successfully verified against policy.")
        reasons.append("Applicant risk screening completed with acceptable low/medium risk profile.")

    aggregator_decision = AggregatorDecision(
        decision=decision,  # type: ignore[arg-type]
        status=status,      # type: ignore[arg-type]
        reasons=reasons,
        requires_human_review=requires_human_review,
        case_id=case_id,
    )

    log_agent_action(
        actor="decision_aggregator",
        action="aggregate_decision",
        case_id=case_id,
        decision=decision,
        details={
            "status": status,
            "requires_human_review": requires_human_review,
            "reasons": reasons,
            "sanctions_match": sanctions_match,
            "pep_match": pep_match,
            "risk_rating": risk_rating,
            "doc_status": doc_status,
        },
        status="COMPLETED",
    )

    return {
        "step_count": 1,
        "decision": aggregator_decision.decision,
        "decision_reasons": aggregator_decision.reasons,
        "requires_human_review": aggregator_decision.requires_human_review,
        "human_review_status": status if requires_human_review else "CLEARED",
    }


def run_human_review_gate(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Human Review Gate.

    Activated whenever requires_human_review is True.
    Marks the case for human reviewer intervention and records audit findings.
    """
    case_id = state.get("case_id", "UNKNOWN")
    reasons = state.get("decision_reasons", [])

    log_agent_action(
        actor="human_review_gate",
        action="escalate_to_human_review",
        case_id=case_id,
        decision="PENDING_REVIEW",
        details={
            "status": "PENDING_COMPLIANCE_OFFICER_SIGNOFF",
            "reasons": reasons,
        },
        status="ESCALATED",
    )

    return {
        "step_count": 1,
        "human_review_status": "PENDING_COMPLIANCE_OFFICER_SIGNOFF",
        "errors": [
            {
                "type": "HUMAN_REVIEW_ESCALATION",
                "case_id": case_id,
                "reasons": reasons,
                "status": "ESCALATED",
            }
        ],
    }
