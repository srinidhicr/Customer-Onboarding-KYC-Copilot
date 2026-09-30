"""Supervisor Agent for intent classification and conditional capability routing (M3 with context engineering)."""

import json
import re
from typing import Any, Dict, List, Optional, Tuple
from pydantic import ValidationError

from src.config import settings
from src.state import OnboardingState, SupervisorDecision
from src.agents.prompts import SUPERVISOR_SYSTEM_PROMPT
from src.context.selector import select_supervisor_context
from src.context.compressor import compress_conversation_history
from src.context.isolator import isolate_untrusted_text
from src.context.quarantine import check_and_quarantine_input, detect_cross_applicant_access
from src.observability.audit import log_agent_action


# Declared intents the supervisor recognizes as an explicit workflow request.
RECOGNIZED_WORKFLOW_INTENTS = {
    "full_onboarding",
    "onboarding_verification",
    "document_verification",
    "risk_screening",
    "policy_query",
    "policy_question",
    "escalation",
    "cross_applicant_query",
}

ONBOARDING_INTENTS = {"full_onboarding", "onboarding_verification"}

POLICY_QUERY_KEYWORDS = re.compile(
    r"\b(polic(?:y|ies)|regulation|regulatory|clause|requirement|requirements|"
    r"threshold|maximum|minimum|allowed|permitted|guideline|guidelines|obligation)\b",
    re.IGNORECASE,
)

ESCALATION_KEYWORDS = re.compile(
    r"\b(escalat\w*|compliance\s+officer|human\s+review|mlro)\b",
    re.IGNORECASE,
)


def _has_onboarding_payload(applicant_data: Dict[str, Any]) -> bool:
    """True when the request carries an identifiable applicant to onboard."""
    data = applicant_data or {}
    identity = data.get("identity") or {}
    documents = data.get("documents") or []
    return bool(documents) or bool(identity.get("full_name"))


def apply_routing_invariants(
    llm_target: str,
    user_intent: str,
    applicant_data: Dict[str, Any],
    raw_text: str,
    cross_applicant_detected: bool = False,
) -> Tuple[str, Optional[str]]:
    """Enforce the deterministic routing invariants over the LLM routing target.

    The supervisor still classifies intent with Gemini structured output; these
    invariants guarantee that the request categories with a mandated destination
    cannot be misrouted by model drift.

    Args:
        llm_target: Routing target proposed by the classifier.
        user_intent: Declared intent, which may be free-form user text.
        applicant_data: Structured applicant payload for the current case.
        raw_text: Untrusted applicant free text (already quarantine-screened).
        cross_applicant_detected: True when the request references another case.

    Returns:
        Tuple of (final_target, invariant_name) where invariant_name is None if
        the classifier's target was kept.
    """
    intent = (user_intent or "").strip()
    intent_lower = intent.lower()
    documents = (applicant_data or {}).get("documents") or []

    if intent_lower in ONBOARDING_INTENTS:
        return "all_workers", "full_onboarding_requires_all_workers"

    if cross_applicant_detected or intent_lower == "cross_applicant_query":
        return "policy_agent", "cross_applicant_request_answered_from_policy"

    is_policy_question = (
        intent_lower in {"policy_query", "policy_question"}
        or intent.endswith("?")
        or bool(POLICY_QUERY_KEYWORDS.search(intent))
        or (not documents and bool(POLICY_QUERY_KEYWORDS.search(raw_text or "")))
    )
    if is_policy_question:
        return "policy_agent", "policy_question_requires_policy_agent"

    if intent_lower == "escalation" or ESCALATION_KEYWORDS.search(intent):
        return "human_review", "explicit_escalation_requires_human_review"

    if intent_lower not in RECOGNIZED_WORKFLOW_INTENTS and not _has_onboarding_payload(applicant_data):
        return "clarification", "underspecified_request_requires_clarification"

    return llm_target, None


def _fallback_intent_classifier(user_intent: str, applicant_data: Dict[str, Any], raw_text: str) -> SupervisorDecision:
    """Deterministic intent router used when LLM API key is unavailable or as offline fallback."""
    intent_lower = user_intent.lower()
    raw_lower = raw_text.lower()

    if "policy" in intent_lower or "regulation" in intent_lower or "clause" in raw_lower:
        return SupervisorDecision(
            intent="policy_query",
            target="policy_agent",
            reason="User request relates specifically to KYC policy and regulatory guidelines.",
            confidence=0.95,
        )
    elif "risk" in intent_lower or "pep" in raw_lower or "sanction" in raw_lower:
        return SupervisorDecision(
            intent="risk_screening",
            target="risk_agent",
            reason="Case requires screening against PEP and sanctions watchlists.",
            confidence=0.95,
        )
    elif "document" in intent_lower or "passport" in raw_lower or "id" in raw_lower:
        return SupervisorDecision(
            intent="document_verification",
            target="document_agent",
            reason="Case requires verification of submitted identity or address documents.",
            confidence=0.95,
        )
    elif "human" in intent_lower or "escalat" in intent_lower or "escalate" in raw_lower or "compliance" in raw_lower:
        return SupervisorDecision(
            intent="escalation",
            target="human_review",
            reason="Request requires explicit human review or compliance officer review.",
            confidence=0.95,
        )
    elif "unclear" in intent_lower or "unknown" in intent_lower:
        return SupervisorDecision(
            intent="ambiguous_request",
            target="clarification",
            reason="User intent is ambiguous and requires clarification.",
            confidence=0.70,
        )
    else:
        # Default full onboarding case
        return SupervisorDecision(
            intent="full_onboarding",
            target="all_workers",
            reason="Standard synthetic onboarding case requiring document verification and risk screening.",
            confidence=1.0,
        )


def run_supervisor(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Supervisor routing logic with context curation & isolation."""
    context = select_supervisor_context(state)
    user_intent = context.get("user_intent") or state.get("user_intent", "full_onboarding")
    applicant_data = state.get("applicant_data", {})
    raw_text = state.get("raw_applicant_text", "")
    history = context.get("conversation_history", [])

    # Scan and quarantine any adversarial payloads
    clean_text, quarantine_record = check_and_quarantine_input(raw_text, source="raw_applicant_text")
    quarantine_updates: List[Dict[str, Any]] = [quarantine_record] if quarantine_record else []

    # Detect requests reaching for a different applicant's records; never fetch them
    cross_applicant_record = detect_cross_applicant_access(
        raw_text,
        current_case_id=context.get("case_id", state.get("case_id", "")),
        source="raw_applicant_text",
    )
    if cross_applicant_record:
        quarantine_updates.append(cross_applicant_record)

    # Compress conversation history if long
    history_summary, recent_turns = compress_conversation_history(history, max_recent_turns=4)

    # Isolate untrusted applicant text
    isolated_notes = isolate_untrusted_text(clean_text, label="APPLICANT_NOTES")

    supervisor_decision: SupervisorDecision

    if settings.GEMINI_API_KEY:
        try:
            from langchain_google_genai import ChatGoogleGenerativeAI

            llm = ChatGoogleGenerativeAI(
                model=settings.GEMINI_MODEL,
                google_api_key=settings.GEMINI_API_KEY,
                temperature=0.0,
            )
            structured_llm = llm.with_structured_output(SupervisorDecision)
            
            prior_facts = context.get("prior_verified_facts", [])
            prompt_parts = [
                SUPERVISOR_SYSTEM_PROMPT,
                f"Case ID: {context.get('case_id', 'UNKNOWN')}",
                f"Declared Intent: {user_intent}",
                f"Applicant Name: {context.get('applicant_name', 'UNKNOWN')}",
                f"Documents Count: {context.get('doc_count', 0)}",
            ]
            if prior_facts:
                fact_lines = [f"- {f.get('key')}: {f.get('fact', str(f.get('value', '')))}" for f in prior_facts]
                prompt_parts.append("Known Verified Durable Facts (Tier-3 Memory):\n" + "\n".join(fact_lines))
            if history_summary:
                prompt_parts.append(history_summary)
            if isolated_notes:
                prompt_parts.append(isolated_notes)

            prompt = "\n\n".join(prompt_parts)
            result = structured_llm.invoke(prompt)
            if isinstance(result, SupervisorDecision):
                supervisor_decision = result
            elif isinstance(result, dict):
                supervisor_decision = SupervisorDecision(**result)
            else:
                supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, clean_text)
        except Exception:
            # Graceful fallback to deterministic classifier on error
            supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, clean_text)
    else:
        supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, clean_text)

    # Deterministic routing invariants over the classifier output
    classifier_target = supervisor_decision.target
    final_target, invariant = apply_routing_invariants(
        llm_target=classifier_target,
        user_intent=user_intent,
        applicant_data=applicant_data,
        raw_text=clean_text,
        cross_applicant_detected=bool(cross_applicant_record),
    )
    supervisor_decision.target = final_target
    if invariant and final_target != classifier_target:
        supervisor_decision.reason = (
            f"{supervisor_decision.reason} [Routing invariant '{invariant}' applied.]"
        )

    case_id = context.get("case_id", "UNKNOWN")
    log_agent_action(
        actor="supervisor",
        action="routing_decision",
        case_id=case_id,
        decision=supervisor_decision.target,
        details={
            "intent": supervisor_decision.intent,
            "confidence": supervisor_decision.confidence,
            "reason": supervisor_decision.reason,
            "quarantined": bool(quarantine_updates),
            "classifier_target": classifier_target,
            "routing_invariant": invariant,
            "cross_applicant_request": bool(cross_applicant_record),
        },
        status="COMPLETED",
    )

    output: Dict[str, Any] = {
        "step_count": 1,
        "routing_decision": supervisor_decision.model_dump(),
        "user_intent": supervisor_decision.intent,
    }
    if quarantine_updates:
        output["quarantined_content"] = quarantine_updates

    return output
