"""KYC Policy Retrieval Agent (M2 with Chroma RAG)."""

from typing import Any, Dict, List
from src.observability.audit import log_agent_action
from src.state import OnboardingState, PolicyCitation, PolicyQueryResult
from src.tools.rag_tool import retrieve_policy_chunks


def run_policy_agent(state: OnboardingState) -> Dict[str, Any]:
    """LangGraph node: KYC Policy Retrieval Agent.

    Uses Chroma RAG with Sentence Transformers embeddings to retrieve relevant
    policy clauses from data/policy_corpus/, formats citations, and returns
    a structured PolicyQueryResult.
    """
    case_id = state.get("case_id", "UNKNOWN")
    user_intent = state.get("user_intent", "")
    raw_text = state.get("raw_applicant_text", "")
    query = f"{user_intent} {raw_text}".strip()
    if not query:
        query = "KYC customer onboarding identity and document verification policy"

    # Retrieve semantically relevant policy chunks from Chroma vector store
    chunks = retrieve_policy_chunks(query=query, top_k=3)

    citations: List[PolicyCitation] = []
    relevant_clauses: List[Dict[str, Any]] = []

    for chunk in chunks:
        citation = PolicyCitation(
            policy_id=chunk.get("policy_id", "KYC-POL"),
            clause_title=f"{chunk.get('policy_title', '')} - {chunk.get('section', '')}",
            source_file=chunk.get("source_file", ""),
            excerpt=chunk.get("text", "")[:300],
        )
        citations.append(citation)
        relevant_clauses.append({
            "policy_id": chunk.get("policy_id"),
            "section": chunk.get("section"),
            "source_file": chunk.get("source_file"),
            "text": chunk.get("text"),
        })

    summary = (
        f"Retrieved {len(citations)} relevant policy clause(s) from Chroma for query: '{query}'."
    )
    result = PolicyQueryResult(
        query=query,
        relevant_clauses=relevant_clauses,
        citations=citations,
        summary=summary,
    )

    log_agent_action(
        actor="policy_agent",
        action="retrieve_policy",
        case_id=case_id,
        decision="SUCCESS",
        details={
            "query": query,
            "citations_count": len(citations),
            "policy_ids": [c.policy_id for c in citations],
        },
        status="COMPLETED",
    )

    return {
        "step_count": 1,
        "policy_result": result.model_dump(),
        "policy_citations": [c.model_dump() for c in citations],
        "retrieved_chunks": chunks,
    }
