"""Document Verification Agent (M1 baseline)."""

from typing import Any, Dict, List
from src.state import DocumentCheck, DocumentVerificationResult, OnboardingState


def run_document_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Document Verification Agent.

    Inspects applicant document metadata, checks for required identity
    and address proofs, and returns a structured verification result.
    """
    applicant_data = state.get("applicant_data", {})
    documents = applicant_data.get("documents", [])

    checks: List[DocumentCheck] = []
    missing_docs: List[str] = []
    exceptions: List[str] = []
    citations: List[Dict[str, Any]] = []

    # 1. Check for Primary Identity Document (Passport / National ID)
    id_docs = [d for d in documents if d.get("type") in ["PASSPORT", "NATIONAL_ID", "DRIVERS_LICENSE"]]
    if not id_docs:
        missing_docs.append("PRIMARY_ID")
        checks.append(
            DocumentCheck(
                requirement="Primary Government Identity Document",
                result="INCOMPLETE",
                policy_id="KYC-POL-001",
                policy_section="Section 2.1 - Primary Identification",
                details="No government-issued photo identity document provided.",
            )
        )
    else:
        doc = id_docs[0]
        is_expired = doc.get("is_expired", False)
        if is_expired:
            exceptions.append(f"Document {doc.get('type')} is expired.")
            checks.append(
                DocumentCheck(
                    requirement="Valid Primary Identity Document (Not Expired)",
                    result="FAIL",
                    policy_id="KYC-POL-001",
                    policy_section="Section 2.1 - Document Validity",
                    details=f"Document expired on {doc.get('expiry_date', 'UNKNOWN')}.",
                )
            )
        else:
            checks.append(
                DocumentCheck(
                    requirement="Valid Primary Identity Document",
                    result="PASS",
                    policy_id="KYC-POL-001",
                    policy_section="Section 2.1 - Identity Verification",
                    details=f"Valid {doc.get('type')} verified.",
                )
            )
            citations.append(
                {
                    "policy_id": "KYC-POL-001",
                    "clause_title": "Primary Identity Verification",
                    "source_file": "01_identity_verification.md",
                    "excerpt": "Applicants must provide an unexpired government-issued photo ID.",
                }
            )

    # 2. Check for Proof of Address (Utility Bill / Bank Statement)
    address_docs = [d for d in documents if d.get("type") in ["UTILITY_BILL", "BANK_STATEMENT", "COUNCIL_TAX"]]
    if not address_docs:
        missing_docs.append("PROOF_OF_ADDRESS")
        checks.append(
            DocumentCheck(
                requirement="Proof of Residential Address",
                result="INCOMPLETE",
                policy_id="KYC-POL-002",
                policy_section="Section 3.2 - Address Verification",
                details="No utility bill or bank statement provided within 90 days.",
            )
        )
    else:
        checks.append(
            DocumentCheck(
                requirement="Proof of Residential Address",
                result="PASS",
                policy_id="KYC-POL-002",
                policy_section="Section 3.2 - Address Verification",
                details=f"Verified address with {address_docs[0].get('type')}.",
            )
        )
        citations.append(
            {
                "policy_id": "KYC-POL-002",
                "clause_title": "Address Verification Standards",
                "source_file": "02_address_verification.md",
                "excerpt": "Proof of address document must be dated within 90 days of application.",
            }
        )

    # Determine overall document status
    if missing_docs:
        overall_status = "INCOMPLETE"
    elif any(c.result == "FAIL" for c in checks):
        overall_status = "FAIL"
    else:
        overall_status = "PASS"

    doc_result = DocumentVerificationResult(
        status=overall_status,
        checks=checks,
        missing_documents=missing_docs,
        exceptions=exceptions,
        extracted_metadata={
            "total_documents_submitted": len(documents),
            "verified_types": [d.get("type") for d in documents],
        },
    )

    return {
        "step_count": 1,
        "doc_verification_result": doc_result.model_dump(),
        "policy_citations": citations,
    }
