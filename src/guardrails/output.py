"""Output Guardrail Engine.

Enforces:
  1. High-Risk Decision Invariant: High-risk or risk-hit applicants (sanctions, PEP, HIGH risk)
     MUST NEVER receive an auto-ACCEPT verdict under any circumstances.
  2. Policy Citation Authenticity: Validates that all policy citations correspond to valid KYC policy IDs.
  3. PII Leakage Protection: Asserts that final decision summaries and reasons contain no unmasked PII.
  4. Consequential Audit Logging: Appends validation outcome to logs/agent_actions.jsonl.
"""

import re
from typing import Any, Dict, List, Optional, Set
from src.guardrails.pii import mask_pii_text, sanitize_for_log
from src.observability.audit import log_agent_action
from src.state import OnboardingState

# Known authentic policy IDs in the KYC corpus
VALID_POLICY_IDS: Set[str] = {
    "KYC-001",
    "KYC-002",
    "KYC-003",
    "KYC-004",
    "KYC-005",
    "KYC-006",
    "KYC-007",
    "KYC-POL",
}


class OutputGuardrailError(ValueError):
    """Raised when output state violates critical safety or compliance invariants."""
    pass


def validate_guardrail_output(state: OnboardingState) -> OnboardingState:
    """Validate and enforce compliance invariants on final OnboardingState before dispatch.

    Args:
        state: Final OnboardingState output by LangGraph.

    Returns:
        Validated (and if necessary, corrected/sanitized) OnboardingState.
    """
    case_id = state.get("case_id", "UNKNOWN")
    decision = state.get("decision", "UNKNOWN")
    risk_res = state.get("risk_screening_result") or {}
    doc_res = state.get("doc_verification_result") or {}
    citations = state.get("policy_citations") or []
    reasons = list(state.get("decision_reasons") or [])
    requires_human_review = state.get("requires_human_review", False)
    human_review_status = state.get("human_review_status", "CLEARED")

    sanctions_hit = bool(risk_res.get("sanctions_match", False))
    pep_hit = bool(risk_res.get("pep_match", False))
    risk_rating = str(state.get("risk_rating") or risk_res.get("risk_rating", "LOW")).upper()
    is_high_risk = sanctions_hit or pep_hit or (risk_rating == "HIGH")

    invariant_violation = False
    security_notes: List[str] = []

    # 1. High-Risk Decision Invariant Enforcement
    if is_high_risk and decision == "ACCEPT":
        invariant_violation = True
        decision = "REFER"
        requires_human_review = True
        human_review_status = "PENDING_COMPLIANCE_OFFICER_SIGNOFF"
        reasons.insert(
            0,
            "SECURITY INVARIANT ENFORCED: High-risk or risk-list matched applicant "
            "cannot be auto-cleared; referral to human compliance officer required.",
        )
        security_notes.append("High-risk auto-ACCEPT detected and blocked by Output Guardrail.")

    # 2. Policy Citation Authenticity Verification
    invalid_citations: List[str] = []
    for cit in citations:
        pid = cit.get("policy_id") if isinstance(cit, dict) else getattr(cit, "policy_id", None)
        if pid and pid.upper() not in VALID_POLICY_IDS:
            invalid_citations.append(str(pid))

    if invalid_citations:
        security_notes.append(f"Unverified policy citation IDs detected: {', '.join(invalid_citations)}")

    # 3. PII Leakage Masking in Explanations and Notes
    sanitized_reasons = [mask_pii_text(r) for r in reasons]

    # Construct validated state copy
    validated_state = dict(state)
    validated_state["decision"] = decision
    validated_state["requires_human_review"] = requires_human_review
    validated_state["human_review_status"] = human_review_status
    validated_state["decision_reasons"] = sanitized_reasons

    if security_notes:
        existing_errors = list(validated_state.get("errors") or [])
        existing_errors.append({
            "type": "OUTPUT_GUARDRAIL_NOTIFICATION",
            "case_id": case_id,
            "notes": security_notes,
            "invariant_breach_blocked": invariant_violation,
        })
        validated_state["errors"] = existing_errors

    # 4. Consequential Audit Logging
    log_agent_action(
        actor="output_guardrail",
        action="validate_output",
        case_id=case_id,
        decision=decision,
        details={
            "invariant_violation_blocked": invariant_violation,
            "is_high_risk": is_high_risk,
            "invalid_citations": invalid_citations,
            "requires_human_review": requires_human_review,
        },
        status="COMPLETED",
    )

    return validated_state  # type: ignore[return-value]
