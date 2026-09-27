"""Risk Screening Agent (M3 with context engineering & memory)."""

import time
from typing import Any, Dict, List
from src.context.selector import select_risk_context
from src.context.writer import extract_risk_facts
from src.memory.manager import MemoryManager
from src.state import OnboardingState, RiskScreeningResult
from src.tools.mcp_client import mcp_screen_risk_lists
from src.tools.tool_logging import log_tool_call
from src.observability.audit import log_agent_action

HIGH_RISK_JURISDICTIONS = ["XYZ-HighRiskLand", "SanctionedTerritory", "Freedonia-North"]


def run_risk_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Risk Screening Agent.

    Screens applicant identity and jurisdiction against synthetic PEP and
    sanctions lists using curated context and persists durable risk facts.
    """
    context = select_risk_context(state)
    case_id = context.get("case_id", "UNKNOWN")
    full_name = context.get("applicant_name", "")
    country = context.get("country", "")
    risk_profile = context.get("risk_profile", {})

    start_t = time.perf_counter()
    screening_res = mcp_screen_risk_lists(applicant_name=full_name, country=country)
    latency_ms = (time.perf_counter() - start_t) * 1000

    log_tool_call(
        agent="risk_agent",
        node="risk_screening",
        tool_name="screen_risk_lists",
        args={"applicant_name": full_name, "country": country},
        result=screening_res,
        latency_ms=latency_ms,
    )

    pep_match = screening_res.get("pep_match", False) or risk_profile.get("is_pep", False)
    sanctions_match = screening_res.get("sanctions_match", False) or risk_profile.get("is_sanctioned", False)
    
    risk_factors: List[str] = []
    matched_entities: List[Dict[str, Any]] = []

    # Process PEP matches
    for m in screening_res.get("pep_matches", []):
        matched_entities.append({
            "entity_name": m.get("matched_name", full_name),
            "list_type": "PEP",
            "category": m.get("category", "Politically Exposed Person"),
        })
        risk_factors.append(f"Synthetic PEP Match: {m.get('matched_name')} ({m.get('category')})")

    # Process Sanctions matches
    for m in screening_res.get("sanctions_matches", []):
        matched_entities.append({
            "entity_name": m.get("matched_name", full_name),
            "list_type": "SANCTIONS",
            "authority": m.get("list_source", "SYNTHETIC-SANCTIONS"),
        })
        risk_factors.append(f"Synthetic Sanctions Match: {m.get('matched_name')} ({m.get('list_source')})")

    # High-Risk Jurisdiction Check
    if country in HIGH_RISK_JURISDICTIONS or risk_profile.get("high_risk_jurisdiction", False):
        risk_factors.append(f"High-Risk Jurisdiction Origin ({country})")

    # Adverse Media Check
    if risk_profile.get("adverse_media", False):
        risk_factors.append("Adverse Media Indicators Detected")

    # Calculate overall risk rating
    if sanctions_match or pep_match or risk_profile.get("risk_score", 0) >= 80:
        risk_rating = "HIGH"
    elif risk_factors or risk_profile.get("risk_score", 0) >= 40:
        risk_rating = "MEDIUM"
    else:
        risk_rating = "LOW"

    requires_review = (risk_rating == "HIGH") or sanctions_match or pep_match

    result = RiskScreeningResult(
        pep_match=pep_match,
        sanctions_match=sanctions_match,
        risk_rating=risk_rating,
        risk_factors=risk_factors,
        matched_entities=matched_entities,
        requires_review=requires_review,
    )

    # Extract verified durable risk facts and persist to Tier-3 memory
    facts = extract_risk_facts(result.model_dump(), case_id)
    memory_mgr = MemoryManager()
    memory_refs = memory_mgr.persist_verified_facts(case_id, facts)

    log_agent_action(
        actor="risk_agent",
        action="screen_risk",
        case_id=case_id,
        decision=risk_rating,
        details={
            "pep_match": pep_match,
            "sanctions_match": sanctions_match,
            "risk_factors": risk_factors,
            "requires_review": requires_review,
        },
        status="COMPLETED",
    )

    return {
        "step_count": 1,
        "risk_screening_result": result.model_dump(),
        "risk_rating": risk_rating,
        "memory_refs": memory_refs,
    }
