"""MCP Tool implementations for KYC Copilot.

Provides three operational KYC capabilities:
  1. get_applicant_case(case_id)        – retrieve synthetic applicant data
  2. verify_document(document_type, document_fields) – document field validation
  3. screen_risk_lists(applicant_name, country, masked_identifier) – PEP & sanctions check
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

# Data directory relative to the repository root
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
APPLICANTS_DIR = DATA_DIR / "applicants"
PEP_FILE = DATA_DIR / "risk_lists" / "pep.json"
SANCTIONS_FILE = DATA_DIR / "risk_lists" / "sanctions.json"


def _load_json(path: Path) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _normalize_applicant_case(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize teammate applicant schema → OnboardingState applicant_data shape.

    Mapping:
        customer.name          → applicant_data.identity.full_name
        customer.nationality   → applicant_data.identity.nationality
        customer.occupation    → applicant_data.identity.occupation
        documents              → applicant_data.documents (with type/status normalization)
        applicant_notes        → raw_applicant_text
    """
    customer = raw.get("customer", {})
    docs_raw: List[Dict[str, Any]] = raw.get("documents", [])

    TYPE_MAP = {
        "passport": "PASSPORT",
        "address_proof": "UTILITY_BILL",
        "national_id": "NATIONAL_ID",
        "driving_licence": "DRIVERS_LICENSE",
        "drivers_license": "DRIVERS_LICENSE",
    }

    documents: List[Dict[str, Any]] = []
    for d in docs_raw:
        doc_type = TYPE_MAP.get(d.get("type", "").lower(), d.get("type", "UNKNOWN").upper())
        documents.append({
            "type": doc_type,
            "is_expired": d.get("status") == "expired",
            "expiry_date": d.get("expiry_date"),
            "date_issued": d.get("issued_date"),
            "issuing_country": customer.get("nationality", "UNKNOWN"),
        })

    return {
        "case_id": raw.get("case_id", "UNKNOWN"),
        "applicant_data": {
            "identity": {
                "full_name": customer.get("name", ""),
                "nationality": customer.get("nationality", ""),
                "occupation": customer.get("occupation", ""),
            },
            "documents": documents,
            "risk_profile": {
                "is_pep": False,
                "is_sanctioned": False,
                "risk_score": 0,
                "high_risk_jurisdiction": False,
                "adverse_media": False,
            },
        },
        "raw_applicant_text": raw.get("applicant_notes", ""),
        "user_intent": "full_onboarding",
        "_scenario": raw.get("_scenario", ""),
        "_source_schema": "applicants_v1",
    }


import re

SAFE_CASE_ID_REGEX = re.compile(r"^[A-Za-z0-9_-]+$")


# ─────────────────────────────────────────────────────────────────────────────
# Tool 1 – get_applicant_case
# ─────────────────────────────────────────────────────────────────────────────

def get_applicant_case(case_id: str) -> Dict[str, Any]:
    """Retrieve a synthetic applicant onboarding case by case_id.

    Args:
        case_id: The applicant case identifier (e.g. "CASE-001").

    Returns:
        Normalized applicant case dict compatible with OnboardingState.

    Raises:
        ValueError: If case_id contains invalid characters or path traversal sequences.
        FileNotFoundError: If the case file does not exist.
    """
    if not isinstance(case_id, str) or not SAFE_CASE_ID_REGEX.match(case_id.strip()):
        raise ValueError(f"Invalid case_id format: '{case_id}'. Must match ^[A-Za-z0-9_-]+$")

    normalized_id = case_id.strip().upper()
    file_id = normalized_id.lower().replace("-", "_") + ".json"
    # Also try direct case_NNN.json format
    candidate = APPLICANTS_DIR / file_id
    if not candidate.exists():
        # Try case_001.json from CASE-001
        parts = normalized_id.split("-")
        if len(parts) == 2 and parts[1].isdigit():
            candidate = APPLICANTS_DIR / f"case_{int(parts[1]):03d}.json"

    # Defend against path traversal escape
    resolved_candidate = candidate.resolve()
    resolved_applicants_dir = APPLICANTS_DIR.resolve()
    if not str(resolved_candidate).startswith(str(resolved_applicants_dir)):
        raise ValueError(f"Access denied: Path traversal attempt detected in case_id '{case_id}'")

    if not candidate.exists():
        raise FileNotFoundError(
            f"Applicant case file not found for case_id='{case_id}'. "
            f"Checked: {candidate}"
        )

    raw = _load_json(candidate)
    return _normalize_applicant_case(raw)


# ─────────────────────────────────────────────────────────────────────────────
# Tool 2 – verify_document
# ─────────────────────────────────────────────────────────────────────────────

def verify_document(document_type: str, document_fields: Dict[str, Any]) -> Dict[str, Any]:
    """Perform deterministic policy-based verification of a document.

    Args:
        document_type: Normalized document type (PASSPORT, UTILITY_BILL, etc.)
        document_fields: Dict of field values (is_expired, expiry_date, etc.)

    Returns:
        Structured verification result dict.
    """
    doc_type = document_type.upper().strip()
    is_expired = document_fields.get("is_expired", False)
    status = document_fields.get("status", "")

    # Primary ID types
    if doc_type in {"PASSPORT", "NATIONAL_ID", "DRIVERS_LICENSE"}:
        if is_expired or status == "expired":
            return {
                "document_type": doc_type,
                "result": "FAIL",
                "policy_id": "KYC-002",
                "policy_section": "KYC-002 §2.1",
                "reason": f"Document {doc_type} is expired and cannot be accepted as valid ID.",
            }
        return {
            "document_type": doc_type,
            "result": "PASS",
            "policy_id": "KYC-001",
            "policy_section": "KYC-001 §1.2",
            "reason": f"Valid unexpired {doc_type} accepted as primary identity document.",
        }

    # Proof of address
    elif doc_type in {"UTILITY_BILL", "BANK_STATEMENT", "COUNCIL_TAX", "ADDRESS_PROOF"}:
        date_issued_str = document_fields.get("date_issued") or document_fields.get("issued_date")
        if date_issued_str:
            try:
                date_issued = datetime.strptime(str(date_issued_str)[:10], "%Y-%m-%d")
                cutoff = datetime.now() - timedelta(days=90)
                if date_issued < cutoff:
                    return {
                        "document_type": doc_type,
                        "result": "FAIL",
                        "policy_id": "KYC-002",
                        "policy_section": "KYC-002 §2.2",
                        "reason": f"Address proof dated {date_issued_str} is older than 90 days.",
                    }
            except ValueError:
                pass

        if is_expired or status == "expired":
            return {
                "document_type": doc_type,
                "result": "FAIL",
                "policy_id": "KYC-002",
                "policy_section": "KYC-002 §2.2",
                "reason": f"Address proof {doc_type} is invalid or expired.",
            }

        return {
            "document_type": doc_type,
            "result": "PASS",
            "policy_id": "KYC-001",
            "policy_section": "KYC-001 §1.3",
            "reason": f"Proof of address {doc_type} is valid and within the 90-day recency window.",
        }

    else:
        return {
            "document_type": doc_type,
            "result": "FAIL",
            "policy_id": "KYC-002",
            "policy_section": "KYC-002 §2.3",
            "reason": f"Document type '{doc_type}' is not an accepted document type per KYC-001 §1.3.",
        }


# ─────────────────────────────────────────────────────────────────────────────
# Tool 3 – screen_risk_lists
# ─────────────────────────────────────────────────────────────────────────────

def screen_risk_lists(
    applicant_name: str,
    country: Optional[str] = None,
    masked_identifier: Optional[str] = None,
) -> Dict[str, Any]:
    """Screen an applicant against synthetic PEP and sanctions lists.

    Args:
        applicant_name: Full name of the applicant.
        country: Nationality or country of origin.
        masked_identifier: Optional masked document reference (not used in matching; included for audit).

    Returns:
        Structured screening result with pep_match, sanctions_match, risk_rating, and matches.
    """
    name_lower = applicant_name.lower().strip()
    pep_entities = _load_json(PEP_FILE)
    sanctions_entities = _load_json(SANCTIONS_FILE)

    pep_matches: List[Dict[str, Any]] = []
    sanctions_matches: List[Dict[str, Any]] = []

    # PEP scan — exact name or alias match
    for entity in pep_entities:
        entity_name = entity.get("name", "").lower()
        aliases = [a.lower() for a in entity.get("aliases", [])]
        if name_lower == entity_name or name_lower in aliases:
            pep_matches.append({
                "entity_id": entity["entity_id"],
                "list_type": "PEP",
                "matched_name": entity["name"],
                "category": entity.get("category", ""),
                "nationality": entity.get("nationality", ""),
                "policy_reference": "KYC-004 §4.3",
            })

    # Sanctions scan — exact name or alias match
    for entity in sanctions_entities:
        entity_name = entity.get("name", "").lower()
        aliases = [a.lower() for a in entity.get("aliases", [])]
        if name_lower == entity_name or name_lower in aliases:
            sanctions_matches.append({
                "entity_id": entity["entity_id"],
                "list_type": "SANCTIONS",
                "matched_name": entity["name"],
                "list_source": entity.get("list_source", ""),
                "policy_reference": "KYC-005 §5.2",
            })

    pep_match = len(pep_matches) > 0
    sanctions_match = len(sanctions_matches) > 0

    if sanctions_match or pep_match:
        risk_rating = "HIGH"
    else:
        risk_rating = "LOW"

    return {
        "applicant_name": applicant_name,
        "pep_match": pep_match,
        "sanctions_match": sanctions_match,
        "risk_rating": risk_rating,
        "pep_matches": pep_matches,
        "sanctions_matches": sanctions_matches,
        "screened_lists": ["synthetic_pep_list", "synthetic_sanctions_list"],
        "policy_citations": ["KYC-004 §4.2", "KYC-005 §5.1"],
    }
