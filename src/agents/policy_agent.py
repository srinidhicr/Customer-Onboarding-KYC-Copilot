"""KYC Policy Retrieval Agent (M1 baseline)."""

from typing import Any, Dict, List
from src.state import OnboardingState, PolicyCitation, PolicyQueryResult


# Baseline synthetic policy corpus for M1 stub interface
SYNTHETIC_POLICY_CLAUSES = [
    {
        "policy_id": "KYC-POL-001",
        "clause_title": "Primary Identity Verification",
        "source_file": "01_identity_verification.md",
        "keywords": ["passport", "id", "identity", "driver", "license", "government"],
        "excerpt": "All applicants must provide a valid, unexpired government-issued photo ID (passport, national ID, or driver's license).",
    },
    {
        "policy_id": "KYC-POL-002",
        "clause_title": "Address Verification Standards",
        "source_file": "02_address_verification.md",
        "keywords": ["address", "utility", "bill", "residence", "bank statement"],
        "excerpt": "Proof of residential address must be dated within 90 days of application and match the declared residential address.",
    },
    {
        "policy_id": "KYC-POL-003",
        "clause_title": "PEP and Enhanced Due Diligence",
        "source_file": "05_pep_screening.md",
        "keywords": ["pep", "politically exposed", "edd", "enhanced due diligence"],
        "excerpt": "Applicants identified as Politically Exposed Persons (PEPs) must undergo Enhanced Due Diligence (EDD) and Compliance Officer sign-off.",
    },
    {
        "policy_id": "KYC-POL-004",
        "clause_title": "Sanctions and Watchlist Enforcement",
        "source_file": "06_sanctions_screening.md",
        "keywords": ["sanction", "watchlist", "prohibited", "ofac", "un"],
        "excerpt": "Immediate refusal or referral to Legal/Compliance is mandatory for any confirmed matches against applicable sanctions lists.",
    },
]


def run_policy_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: KYC Policy Retrieval Agent.

    Retrieves relevant policy clauses based on user intent and raw text queries.
    In M2, this will be connected to the Chroma vector store.
    """
    user_intent = state.get("user_intent", "")
    raw_text = state.get("raw_applicant_text", "")
    query = f"{user_intent} {raw_text}".lower()

    matched_clauses: List[Dict[str, Any]] = []
    citations: List[PolicyCitation] = []

    for clause in SYNTHETIC_POLICY_CLAUSES:
        if any(kw in query for kw in clause["keywords"]):
            matched_clauses.append(clause)
            citations.append(
                PolicyCitation(
                    policy_id=clause["policy_id"],
                    clause_title=clause["clause_title"],
                    source_file=clause["source_file"],
                    excerpt=clause["excerpt"],
                )
            )

    # Fallback default if no specific keyword matched
    if not matched_clauses:
        matched_clauses = [SYNTHETIC_POLICY_CLAUSES[0]]
        citations = [
            PolicyCitation(
                policy_id=SYNTHETIC_POLICY_CLAUSES[0]["policy_id"],
                clause_title=SYNTHETIC_POLICY_CLAUSES[0]["clause_title"],
                source_file=SYNTHETIC_POLICY_CLAUSES[0]["source_file"],
                excerpt=SYNTHETIC_POLICY_CLAUSES[0]["excerpt"],
            )
        ]

    summary = f"Retrieved {len(matched_clauses)} relevant policy clause(s) for query: '{user_intent}'."
    result = PolicyQueryResult(
        query=user_intent,
        relevant_clauses=matched_clauses,
        citations=citations,
        summary=summary,
    )

    return {
        "step_count": 1,
        "policy_result": result.model_dump(),
        "policy_citations": [c.model_dump() for c in citations],
    }
