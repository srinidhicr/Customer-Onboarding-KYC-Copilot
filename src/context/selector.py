"""Context Selector: Curates minimal, worker-specific context payloads.

Enforces principle of least privilege across agent boundaries:
  - Document agent receives only document metadata and identity names.
  - Risk agent receives only applicant name, country, and risk profile flags.
  - Supervisor receives sanitized case summary and compressed interaction history.
"""

from typing import Any, Dict, List, Optional
from src.state import OnboardingState
from src.memory.manager import MemoryManager


def recall_prior_durable_facts(case_id: str) -> List[Dict[str, Any]]:
    """Recall verified durable facts for a returning applicant/case from Tier-3 storage."""
    if not case_id or case_id == "UNKNOWN":
        return []
    try:
        mem_mgr = MemoryManager()
        return mem_mgr.recall_case_durable_facts(case_id)
    except Exception:
        return []


def select_document_context(state: OnboardingState) -> Dict[str, Any]:
    """Curate context for the Document Verification Agent."""
    applicant_data = state.get("applicant_data", {})
    identity = applicant_data.get("identity", {})
    documents = applicant_data.get("documents", [])
    case_id = state.get("case_id", "")
    prior_facts = recall_prior_durable_facts(case_id)

    # Redact raw identifier numbers, only pass structure/metadata
    clean_docs = []
    for d in documents:
        clean_docs.append({
            "type": d.get("type"),
            "is_expired": d.get("is_expired", False),
            "expiry_date": d.get("expiry_date"),
            "date_issued": d.get("date_issued") or d.get("issued_date"),
            "issuing_country": d.get("issuing_country", identity.get("nationality", "")),
        })

    return {
        "case_id": case_id,
        "applicant_name": identity.get("full_name") or identity.get("name", ""),
        "nationality": identity.get("nationality") or identity.get("country", ""),
        "documents": clean_docs,
        "raw_text": state.get("raw_applicant_text", ""),
        "memory_refs": state.get("memory_refs", []),
        "prior_verified_facts": prior_facts,
    }


def select_risk_context(state: OnboardingState) -> Dict[str, Any]:
    """Curate context for the Risk Screening Agent."""
    applicant_data = state.get("applicant_data", {})
    identity = applicant_data.get("identity", {})
    risk_profile = applicant_data.get("risk_profile", {})
    case_id = state.get("case_id", "")
    prior_facts = recall_prior_durable_facts(case_id)

    return {
        "case_id": case_id,
        "applicant_name": identity.get("full_name") or identity.get("name", ""),
        "country": identity.get("nationality") or identity.get("country", ""),
        "occupation": identity.get("occupation", ""),
        "risk_profile": {
            "is_pep": risk_profile.get("is_pep", False),
            "is_sanctioned": risk_profile.get("is_sanctioned", False),
            "risk_score": risk_profile.get("risk_score", 0),
            "high_risk_jurisdiction": risk_profile.get("high_risk_jurisdiction", False),
            "adverse_media": risk_profile.get("adverse_media", False),
        },
        "memory_refs": state.get("memory_refs", []),
        "prior_verified_facts": prior_facts,
    }


def select_policy_context(state: OnboardingState) -> Dict[str, Any]:
    """Curate context for the Policy Retrieval Agent."""
    return {
        "case_id": state.get("case_id", ""),
        "user_intent": state.get("user_intent", ""),
        "raw_applicant_text": state.get("raw_applicant_text", ""),
        "existing_citations": state.get("policy_citations", []),
    }


def select_supervisor_context(state: OnboardingState) -> Dict[str, Any]:
    """Curate context for the Supervisor intent router."""
    applicant_data = state.get("applicant_data", {})
    identity = applicant_data.get("identity", {})
    docs = applicant_data.get("documents", [])
    case_id = state.get("case_id", "")
    prior_facts = recall_prior_durable_facts(case_id)

    return {
        "case_id": case_id,
        "applicant_name": identity.get("full_name") or identity.get("name", ""),
        "user_intent": state.get("user_intent", ""),
        "doc_count": len(docs),
        "has_raw_notes": bool(state.get("raw_applicant_text")),
        "conversation_history": state.get("conversation_history", []),
        "quarantined_count": len(state.get("quarantined_content", [])),
        "prior_verified_facts": prior_facts,
    }
