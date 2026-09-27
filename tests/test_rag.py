"""Tests for Chroma RAG Tool and Policy Agent Integration."""

import pytest
from src.tools.rag_tool import retrieve_policy_chunks, get_policy_collection
from src.agents.policy_agent import run_policy_agent
from src.state import create_initial_state


def test_chroma_collection_indexing():
    """Verify Chroma collection indexes all policy files."""
    collection = get_policy_collection()
    assert collection.count() > 0


def test_retrieve_policy_chunks_passport():
    """Verify semantic search returns relevant identity verification policy chunks."""
    results = retrieve_policy_chunks("What documents are accepted as primary photo ID?", top_k=3)
    assert len(results) > 0
    # Top result should reference KYC-001 or identity/document policy
    policy_ids = [r["policy_id"] for r in results]
    assert any("KYC-001" in pid or "KYC-002" in pid for pid in policy_ids)
    assert "source_file" in results[0]
    assert "section" in results[0]


def test_retrieve_policy_chunks_pep_screening():
    """Verify search for PEP policy returns KYC-004 chunks."""
    results = retrieve_policy_chunks("What are the requirements for politically exposed persons?", top_k=3)
    assert len(results) > 0
    policy_ids = [r["policy_id"] for r in results]
    assert any("KYC-004" in pid or "KYC-006" in pid for pid in policy_ids)


def test_retrieve_policy_chunks_with_filter():
    """Verify search filtered by policy_id returns only matching policy."""
    results = retrieve_policy_chunks("sanctions rules", top_k=2, filter_policy_id="KYC-005")
    assert len(results) > 0
    for r in results:
        assert r["policy_id"] == "KYC-005"


def test_policy_agent_node_execution():
    """Verify run_policy_agent returns structured PolicyQueryResult with citations."""
    state = create_initial_state(
        case_id="TEST-POLICY-01",
        applicant_data={},
        raw_applicant_text="Can I provide an electricity bill from 4 months ago?",
        user_intent="policy_query",
    )
    update = run_policy_agent(state)
    assert "policy_result" in update
    assert "policy_citations" in update
    assert len(update["policy_citations"]) > 0
    assert update["step_count"] == 1
