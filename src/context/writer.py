"""Context Writer: Extracts verified structured facts from node execution outputs.

Security Invariant:
  Never extract or persist raw plaintext document numbers, DOBs, or unquarantined PII.
  Only store safe, verified facts (e.g. document_verified=True, risk_rating=LOW).
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def extract_document_facts(doc_result: Dict[str, Any], case_id: str) -> List[Dict[str, Any]]:
    """Extract durable verified document facts from DocumentVerificationResult."""
    facts = []
    status = doc_result.get("status", "INCOMPLETE")
    meta = doc_result.get("extracted_metadata", {})
    verified_types = meta.get("verified_types", [])

    now = datetime.now(timezone.utc).isoformat()

    if status == "PASS":
        facts.append({
            "key": "primary_identity_verified",
            "value": True,
            "fact": f"Primary identity document verified valid for case {case_id}.",
            "verified_types": [t for t in verified_types if t in ["PASSPORT", "NATIONAL_ID", "DRIVERS_LICENSE"]],
            "timestamp": now,
        })
        facts.append({
            "key": "proof_of_address_verified",
            "value": True,
            "fact": f"Proof of address verified within 90-day validity window for case {case_id}.",
            "timestamp": now,
        })
    elif status == "INCOMPLETE":
        missing = doc_result.get("missing_documents", [])
        facts.append({
            "key": "missing_documents_pending",
            "value": missing,
            "fact": f"Missing onboarding documentation ({', '.join(missing)}) pending submission.",
            "timestamp": now,
        })

    return facts


def extract_risk_facts(risk_result: Dict[str, Any], case_id: str) -> List[Dict[str, Any]]:
    """Extract durable risk screening facts from RiskScreeningResult."""
    facts = []
    pep_match = risk_result.get("pep_match", False)
    sanctions_match = risk_result.get("sanctions_match", False)
    risk_rating = risk_result.get("risk_rating", "LOW")

    now = datetime.now(timezone.utc).isoformat()

    facts.append({
        "key": "risk_screening_status",
        "value": {
            "pep_match": pep_match,
            "sanctions_match": sanctions_match,
            "risk_rating": risk_rating,
        },
        "fact": f"Synthetic watchlist screening completed: PEP={pep_match}, Sanctions={sanctions_match}, Rating={risk_rating}.",
        "timestamp": now,
    })

    return facts
