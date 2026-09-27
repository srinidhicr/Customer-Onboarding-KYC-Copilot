"""Supervisor Agent for intent classification and conditional capability routing."""

import json
from typing import Any, Dict
from pydantic import ValidationError

from src.config import settings
from src.state import OnboardingState, SupervisorDecision
from src.agents.prompts import SUPERVISOR_SYSTEM_PROMPT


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
    elif "human" in intent_lower or "escalate" in raw_lower:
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
    """LangGraph node: Supervisor routing logic."""
    user_intent = state.get("user_intent", "full_onboarding")
    applicant_data = state.get("applicant_data", {})
    raw_text = state.get("raw_applicant_text", "")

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
            prompt = (
                f"{SUPERVISOR_SYSTEM_PROMPT}\n\n"
                f"Case ID: {state.get('case_id', 'UNKNOWN')}\n"
                f"Declared Intent: {user_intent}\n"
                f"Applicant Summary: {json.dumps(applicant_data.get('identity', {}))}\n"
                f"Raw Applicant Notes: {raw_text}\n"
            )
            result = structured_llm.invoke(prompt)
            if isinstance(result, SupervisorDecision):
                supervisor_decision = result
            elif isinstance(result, dict):
                supervisor_decision = SupervisorDecision(**result)
            else:
                supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, raw_text)
        except Exception as e:
            # Graceful fallback to deterministic classifier on error
            supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, raw_text)
    else:
        supervisor_decision = _fallback_intent_classifier(user_intent, applicant_data, raw_text)

    return {
        "step_count": 1,
        "routing_decision": supervisor_decision.model_dump(),
        "user_intent": supervisor_decision.intent,
    }
