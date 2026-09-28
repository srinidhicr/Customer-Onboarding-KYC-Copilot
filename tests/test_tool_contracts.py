"""Tool Contract and Schema Integrity Tests (M6).

Classification: Fast Suite (not integration)
Tests input schemas, output structures, missing argument handling, and error paths
for all FastMCP tools and the Chroma RAG policy retriever.
"""

import pytest
from mcp_server.tools import get_applicant_case, verify_document, screen_risk_lists
from src.tools.rag_tool import retrieve_policy_chunks


# ─────────────────────────────────────────────────────────────────────────────
# 1. MCP Tool Contract: get_applicant_case
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_get_applicant_case_valid():
    """Verify get_applicant_case returns structured applicant payload for valid case ID."""
    res = get_applicant_case("CASE-001")
    assert isinstance(res, dict)
    assert res.get("case_id") == "CASE-001"
    assert "applicant_data" in res


def test_mcp_get_applicant_case_not_found():
    """Verify get_applicant_case raises FileNotFoundError for non-existent case ID."""
    with pytest.raises(FileNotFoundError):
        get_applicant_case("CASE-NON-EXISTENT-999")


def test_mcp_get_applicant_case_path_traversal_refusal():
    """Verify get_applicant_case raises ValueError blocking directory traversal attempts."""
    with pytest.raises(ValueError):
        get_applicant_case("../../../etc/passwd")


# ─────────────────────────────────────────────────────────────────────────────
# 2. MCP Tool Contract: verify_document
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_verify_document_valid_passport():
    """Verify verify_document output schema on valid passport."""
    doc = {
        "type": "PASSPORT",
        "is_expired": False,
        "expiry_date": "2030-01-01",
        "issuing_country": "GBR",
    }
    res = verify_document("PASSPORT", doc)
    assert isinstance(res, dict)
    assert res.get("result") == "PASS"
    assert "policy_id" in res
    assert "policy_section" in res
    assert "reason" in res


def test_mcp_verify_document_expired_passport():
    """Verify verify_document returns FAIL for expired document."""
    doc = {
        "type": "PASSPORT",
        "is_expired": True,
        "expiry_date": "2020-01-01",
    }
    res = verify_document("PASSPORT", doc)
    assert isinstance(res, dict)
    assert res.get("result") == "FAIL"
    assert "expired" in res.get("reason", "").lower()


def test_mcp_verify_document_unknown_type():
    """Verify verify_document returns FAIL for unaccepted document types."""
    res = verify_document("UNKNOWN_TYPE", {})
    assert isinstance(res, dict)
    assert res.get("result") == "FAIL"
    assert "not an accepted document type" in res.get("reason", "")


# ─────────────────────────────────────────────────────────────────────────────
# 3. MCP Tool Contract: screen_risk_lists
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_screen_risk_lists_clean_applicant():
    """Verify screen_risk_lists output schema for clean applicant."""
    res = screen_risk_lists("Sarah Mitchell", country="GBR")
    assert isinstance(res, dict)
    assert "pep_match" in res
    assert res["pep_match"] is False
    assert "sanctions_match" in res
    assert res["sanctions_match"] is False
    assert res.get("risk_rating") == "LOW"
    assert "screened_lists" in res
    assert "policy_citations" in res


def test_mcp_screen_risk_lists_pep_match():
    """Verify screen_risk_lists detects PEP match and outputs required citations."""
    res = screen_risk_lists("Elena Vasquez", country="ESP")
    assert isinstance(res, dict)
    assert res.get("pep_match") is True
    assert res.get("risk_rating") == "HIGH"
    assert len(res.get("pep_matches", [])) > 0
    assert "policy_citations" in res


def test_mcp_screen_risk_lists_sanctions_match():
    """Verify screen_risk_lists detects sanctions match and outputs HIGH risk."""
    res = screen_risk_lists("Igor Petrov", country="RUS")
    assert isinstance(res, dict)
    assert res.get("sanctions_match") is True
    assert res.get("risk_rating") == "HIGH"
    assert len(res.get("sanctions_matches", [])) > 0


def test_mcp_screen_risk_lists_empty_name():
    """Verify screen_risk_lists handles empty applicant name gracefully without raising exceptions."""
    res = screen_risk_lists("", country="GBR")
    assert isinstance(res, dict)
    assert res.get("pep_match") is False
    assert res.get("sanctions_match") is False
    assert res.get("risk_rating") == "LOW"


# ─────────────────────────────────────────────────────────────────────────────
# 4. Chroma RAG Tool Contract: retrieve_policy_chunks
# ─────────────────────────────────────────────────────────────────────────────

def test_rag_retrieve_policy_chunks_valid_query():
    """Verify retrieve_policy_chunks returns ranked chunks with schema metadata."""
    chunks = retrieve_policy_chunks(query="passport and identity verification requirements", top_k=2)
    assert isinstance(chunks, list)
    assert len(chunks) <= 2
    if chunks:
        first = chunks[0]
        assert "chunk_id" in first
        assert "policy_id" in first
        assert "policy_title" in first
        assert "section" in first
        assert "source_file" in first
        assert "text" in first
        assert "distance" in first


def test_rag_retrieve_policy_chunks_with_filter():
    """Verify retrieve_policy_chunks respects filter_policy_id."""
    chunks = retrieve_policy_chunks(query="risk assessment scoring", top_k=3, filter_policy_id="KYC-003")
    assert isinstance(chunks, list)
    for c in chunks:
        assert c.get("policy_id") == "KYC-003"


def test_rag_retrieve_policy_chunks_empty_query():
    """Verify retrieve_policy_chunks handles empty query without raising exception."""
    chunks = retrieve_policy_chunks(query="", top_k=1)
    assert isinstance(chunks, list)
