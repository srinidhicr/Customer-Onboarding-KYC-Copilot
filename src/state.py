"""Typed state schema and structured output models for KYC Copilot."""

import operator
from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Structured Pydantic Models for Node Boundaries
# ---------------------------------------------------------------------------


class DocumentCheck(BaseModel):
    """Single document verification check."""

    requirement: str
    result: Literal["PASS", "FAIL", "INCOMPLETE"]
    policy_id: str
    policy_section: str
    details: Optional[str] = None


class DocumentVerificationResult(BaseModel):
    """Structured result produced by the Document Verification Agent."""

    status: Literal["PASS", "FAIL", "INCOMPLETE"]
    checks: List[DocumentCheck] = Field(default_factory=list)
    missing_documents: List[str] = Field(default_factory=list)
    exceptions: List[str] = Field(default_factory=list)
    extracted_metadata: Dict[str, Any] = Field(default_factory=dict)


class RiskScreeningResult(BaseModel):
    """Structured result produced by the Risk Screening Agent."""

    pep_match: bool = False
    sanctions_match: bool = False
    risk_rating: Literal["LOW", "MEDIUM", "HIGH"] = "LOW"
    risk_factors: List[str] = Field(default_factory=list)
    matched_entities: List[Dict[str, Any]] = Field(default_factory=list)
    requires_review: bool = False


class PolicyCitation(BaseModel):
    """Citation to a specific KYC policy clause."""

    policy_id: str
    clause_title: str
    source_file: str
    excerpt: str


class PolicyQueryResult(BaseModel):
    """Structured result produced by the Policy Retrieval Agent."""

    query: str
    relevant_clauses: List[Dict[str, Any]] = Field(default_factory=list)
    citations: List[PolicyCitation] = Field(default_factory=list)
    summary: str = ""


class SupervisorDecision(BaseModel):
    """Structured routing decision produced by the Supervisor."""

    intent: str
    target: Literal[
        "document_agent",
        "risk_agent",
        "policy_agent",
        "all_workers",
        "human_review",
        "clarification",
    ]
    reason: str
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class AggregatorDecision(BaseModel):
    """Final deterministic business rule decision."""

    decision: Literal["ACCEPT", "REQUEST_MORE", "REFER"]
    status: Literal["APPROVED", "DOCUMENTS_REQUIRED", "HUMAN_REVIEW_REQUIRED"]
    reasons: List[str] = Field(default_factory=list)
    requires_human_review: bool = False
    case_id: str


# ---------------------------------------------------------------------------
# Central Typed Graph State (ARCHITECTURE.md Section 13)
# ---------------------------------------------------------------------------


class OnboardingState(TypedDict, total=False):
    """Central typed state for the KYC Copilot LangGraph pipeline."""

    # Case & Identity
    case_id: str
    applicant_data: Dict[str, Any]

    # Untrusted / Quarantined Content
    raw_applicant_text: str
    quarantined_content: Annotated[List[Dict[str, Any]], operator.add]

    # Interaction & Routing
    conversation_history: Annotated[List[Dict[str, Any]], operator.add]
    user_intent: str
    routing_decision: Dict[str, Any]

    # Worker Outputs
    doc_verification_result: Optional[Dict[str, Any]]
    risk_screening_result: Optional[Dict[str, Any]]
    policy_result: Optional[Dict[str, Any]]

    # Evidence & Policy Grounding
    policy_citations: Annotated[List[Dict[str, Any]], operator.add]
    retrieved_chunks: Annotated[List[Dict[str, Any]], operator.add]

    # Deterministic Decision & Human Review
    risk_rating: Optional[str]
    decision: Optional[Literal["ACCEPT", "REQUEST_MORE", "REFER"]]
    decision_reasons: List[str]
    requires_human_review: bool
    human_review_status: Optional[str]

    # Memory & Context Tiers (M3+)
    memory_refs: Annotated[List[str], operator.add]

    # Resilience & Error Tracking
    step_count: Annotated[int, operator.add]
    errors: Annotated[List[Dict[str, Any]], operator.add]


def create_initial_state(
    case_id: str,
    applicant_data: Dict[str, Any],
    raw_applicant_text: str = "",
    user_intent: str = "onboarding_verification",
) -> OnboardingState:
    """Helper to initialize a clean OnboardingState."""
    return {
        "case_id": case_id,
        "applicant_data": applicant_data,
        "raw_applicant_text": raw_applicant_text,
        "quarantined_content": [],
        "conversation_history": [],
        "user_intent": user_intent,
        "routing_decision": {},
        "doc_verification_result": None,
        "risk_screening_result": None,
        "policy_result": None,
        "policy_citations": [],
        "retrieved_chunks": [],
        "risk_rating": None,
        "decision": None,
        "decision_reasons": [],
        "requires_human_review": False,
        "human_review_status": None,
        "memory_refs": [],
        "step_count": 0,
        "errors": [],
    }
