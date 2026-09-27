"""Document Verification Agent (M3 with context engineering & memory)."""

import time
from typing import Any, Dict, List
from src.context.selector import select_document_context
from src.context.writer import extract_document_facts
from src.memory.manager import MemoryManager
from src.state import DocumentCheck, DocumentVerificationResult, OnboardingState
from src.tools.mcp_client import mcp_verify_document
from src.tools.tool_logging import log_tool_call
from src.observability.audit import log_agent_action


def run_document_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: Document Verification Agent.

    Uses curated context payload, invokes verify_document over MCP client,
    extracts durable facts, and persists them into Tier-3 memory.
    """
    context = select_document_context(state)
    case_id = context.get("case_id", "UNKNOWN")
    documents = context.get("documents", [])

    checks: List[DocumentCheck] = []
    missing_docs: List[str] = []
    exceptions: List[str] = []
    citations: List[Dict[str, Any]] = []

    # 1. Primary ID Verification
    id_docs = [
        d for d in documents
        if d.get("type") in ["PASSPORT", "NATIONAL_ID", "DRIVERS_LICENSE"]
    ]

    if not id_docs:
        missing_docs.append("PRIMARY_ID")
        checks.append(
            DocumentCheck(
                requirement="Primary Government Identity Document",
                result="INCOMPLETE",
                policy_id="KYC-001",
                policy_section="KYC-001 §1.2",
                details="No government-issued photo identity document provided.",
            )
        )
    else:
        for doc in id_docs:
            start_t = time.perf_counter()
            tool_res = mcp_verify_document(doc.get("type", "UNKNOWN"), doc)
            latency_ms = (time.perf_counter() - start_t) * 1000

            log_tool_call(
                agent="document_agent",
                node="doc_verification",
                tool_name="verify_document",
                args={"document_type": doc.get("type"), "document_fields": doc},
                result=tool_res,
                latency_ms=latency_ms,
            )

            res_status = tool_res.get("result", "FAIL")
            checks.append(
                DocumentCheck(
                    requirement=f"Primary Identity Document ({doc.get('type')})",
                    result=res_status,
                    policy_id=tool_res.get("policy_id", "KYC-001"),
                    policy_section=tool_res.get("policy_section", "KYC-001 §1.2"),
                    details=tool_res.get("reason", ""),
                )
            )
            if res_status == "FAIL":
                exceptions.append(tool_res.get("reason", f"Document {doc.get('type')} verification failed."))
            else:
                citations.append({
                    "policy_id": tool_res.get("policy_id", "KYC-001"),
                    "clause_title": "Primary Identity Verification",
                    "source_file": "KYC-001_customer_identification.md",
                    "excerpt": tool_res.get("reason", ""),
                })

    # 2. Proof of Address Verification
    address_docs = [
        d for d in documents
        if d.get("type") in ["UTILITY_BILL", "BANK_STATEMENT", "COUNCIL_TAX", "ADDRESS_PROOF"]
    ]

    if not address_docs:
        missing_docs.append("PROOF_OF_ADDRESS")
        checks.append(
            DocumentCheck(
                requirement="Proof of Residential Address",
                result="INCOMPLETE",
                policy_id="KYC-001",
                policy_section="KYC-001 §1.3",
                details="No utility bill or bank statement provided within 90 days.",
            )
        )
    else:
        for doc in address_docs:
            start_t = time.perf_counter()
            tool_res = mcp_verify_document(doc.get("type", "UNKNOWN"), doc)
            latency_ms = (time.perf_counter() - start_t) * 1000

            log_tool_call(
                agent="document_agent",
                node="doc_verification",
                tool_name="verify_document",
                args={"document_type": doc.get("type"), "document_fields": doc},
                result=tool_res,
                latency_ms=latency_ms,
            )

            res_status = tool_res.get("result", "FAIL")
            checks.append(
                DocumentCheck(
                    requirement=f"Proof of Residential Address ({doc.get('type')})",
                    result=res_status,
                    policy_id=tool_res.get("policy_id", "KYC-001"),
                    policy_section=tool_res.get("policy_section", "KYC-001 §1.3"),
                    details=tool_res.get("reason", ""),
                )
            )
            if res_status == "FAIL":
                exceptions.append(tool_res.get("reason", f"Address proof {doc.get('type')} verification failed."))
            else:
                citations.append({
                    "policy_id": tool_res.get("policy_id", "KYC-001"),
                    "clause_title": "Address Verification Standards",
                    "source_file": "KYC-001_customer_identification.md",
                    "excerpt": tool_res.get("reason", ""),
                })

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

    # Extract verified durable facts and persist to Tier-3 memory
    facts = extract_document_facts(doc_result.model_dump(), case_id)
    memory_mgr = MemoryManager()
    memory_refs = memory_mgr.persist_verified_facts(case_id, facts)

    log_agent_action(
        actor="document_agent",
        action="verify_documents",
        case_id=case_id,
        decision=overall_status,
        details={
            "missing_documents": missing_docs,
            "exceptions": exceptions,
            "checks_count": len(checks),
            "citations_count": len(citations),
        },
        status="COMPLETED",
    )

    return {
        "step_count": 1,
        "doc_verification_result": doc_result.model_dump(),
        "policy_citations": citations,
        "memory_refs": memory_refs,
    }
