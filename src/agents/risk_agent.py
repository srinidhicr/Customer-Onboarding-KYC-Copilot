"""Risk Screening Agent (M1 baseline)."""

from typing import Any, Dict, List
from src.state import OnboardingState, RiskScreeningResult


# Synthetic known watchlists for baseline M1 screening
SYNTHETIC_PEP_ENTITIES = ["Alexei Rostova", "Maria Santos-Governor", "Prince Al-Mansoor"]
SYNTHETIC_SANCTIONS_ENTITIES = ["Viktor Bout-Synthetic", "Global Trading Alpha Corp", "Dmitri Volkov-Synthetic"]
HIGH_RISK_JURISDICTIONS = ["XYZ-HighRiskLand", "SanctionedTerritory"]


def run_risk_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Risk Screening Agent.

    Screens applicant identity and jurisdiction against synthetic watchlists,
    calculates risk rating (LOW/MEDIUM/HIGH), and identifies risk factors.
    """
    applicant_data = state.get("applicant_data", {})
    identity = applicant_data.get("identity", {})
    risk_profile = applicant_data.get("risk_profile", {})

    full_name = identity.get("full_name", "")
    country = identity.get("country", "")

    pep_match = False
    sanctions_match = False
    risk_factors: List[str] = []
    matched_entities: List[Dict[str, Any]] = []

    # 1. Sanctions Check
    if full_name in SYNTHETIC_SANCTIONS_ENTITIES or risk_profile.get("is_sanctioned", False):
        sanctions_match = True
        risk_factors.append("Synthetic Sanctions Watchlist Match")
        matched_entities.append(
            {"entity_name": full_name, "list_type": "SANCTIONS", "authority": "SYNTHETIC-OFAC"}
        )

    # 2. PEP Check
    if full_name in SYNTHETIC_PEP_ENTITIES or risk_profile.get("is_pep", False):
        pep_match = True
        risk_factors.append("Synthetic PEP (Politically Exposed Person) Match")
        matched_entities.append(
            {"entity_name": full_name, "list_type": "PEP", "category": "Foreign PEP"}
        )

    # 3. High-Risk Jurisdiction Check
    if country in HIGH_RISK_JURISDICTIONS or risk_profile.get("high_risk_jurisdiction", False):
        risk_factors.append(f"High-Risk Jurisdiction Origin ({country})")

    # 4. Adverse Media or Custom Risk Flags
    if risk_profile.get("adverse_media", False):
        risk_factors.append("Adverse Media Indicators Detected")

    # Derive Risk Rating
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
