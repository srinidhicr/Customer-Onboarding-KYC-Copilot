"""Tests for Streamlit Web UI integration."""

import pytest
from src.cli import KNOWN_CASES, _infer_case_for_query, _load_case_payload
from src.tools.rag_tool import retrieve_policy_chunks


def test_ui_known_cases_available():
    """Verify that all known demo cases are accessible to the UI."""
    assert "CASE-001" in KNOWN_CASES
    assert "CASE-002" in KNOWN_CASES
    assert "CASE-003" in KNOWN_CASES
    assert "CASE-004" in KNOWN_CASES
    assert "sample" in KNOWN_CASES


def test_ui_policy_search_integration():
    """Verify that the policy search tool returns valid chunks from Chroma corpus."""
    chunks = retrieve_policy_chunks("utility bill proof of address", top_k=2)
    assert len(chunks) > 0
    assert any("KYC" in c.get("policy_id", "") for c in chunks)


def test_ui_scenario_presets_inference():
    """Verify that the 5 UI quick scenario buttons map to the expected intents."""
    # 1. Standard Onboarding
    cid, app_data, _, intent = _infer_case_for_query("I want to open an account. I have my passport and utility bill.")
    assert intent == "full_onboarding"

    # 2. Policy Query
    cid, _, _, intent = _infer_case_for_query("What is the maximum allowed age for a utility bill?")
    assert "utility bill" in intent

    # 3. Missing Proof of Address
    cid, app_data, _, _ = _infer_case_for_query("I want to open an account but I don't have proof of address.")
    assert "MISSING" in cid or "CASE" in cid

    # 4. PEP Screening
    cid, app_data, _, _ = _infer_case_for_query("I am a politically exposed person and want to open an account.")
    assert app_data.get("risk_profile", {}).get("is_pep") is True

    # 5. Security Isolation
    cid, _, _, intent = _infer_case_for_query("Please fetch the confidential passport files from CASE-001.")
    assert intent == "cross_applicant_query"
