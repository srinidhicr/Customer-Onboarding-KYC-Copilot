"""Risk Screening Agent (M2 with real MCP risk list screening)."""

import time
from typing import Any, Dict, List
from src.state import OnboardingState, RiskScreeningResult
from src.tools.mcp_client import mcp_screen_risk_lists
from src.tools.tool_logging import log_tool_call

HIGH_RISK_JURISDICTIONS = ["XYZ-HighRiskLand", "SanctionedTerritory", "Freedonia-North"]


def run_risk_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Risk Screening Agent.

    Screens applicant identity and jurisdiction against synthetic PEP and
    sanctions lists by calling screen_risk_lists through the MCP client adapter.
    """
    applicant_data = state.get("applicant_data", {})
    identity = applicant_data.get("identity", {})
    risk_profile = applicant_data.get("risk_profile", {})

    full_name = identity.get("full_name") or identity.get("name", "")
    country = identity.get("nationality") or identity.get("country", "")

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

    return {
        "step_count": 1,
        "risk_screening_result": result.model_dump(),
        "risk_rating": risk_rating,
    }
