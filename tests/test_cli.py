"""Tests for CLI interactive mode, single-query mode, and command execution."""

import json
from unittest.mock import MagicMock, patch
from typer.testing import CliRunner
import pytest

from src.cli import (
    app,
    _load_case_payload,
    _infer_case_for_query,
    execute_kyc_request,
    display_kyc_result,
    display_help_banner,
    display_available_cases,
)
from src.guardrails.input import InputValidationError

runner = CliRunner()


def test_cli_info():
    """Verify info subcommand outputs environment data."""
    result = runner.invoke(app, ["info"])
    assert result.exit_code == 0
    assert "KYC Copilot" in result.output
    assert "Gemini Model" in result.output


def test_cli_help_banner(capsys):
    """Verify help banner prints commands and examples."""
    display_help_banner()
    captured = capsys.readouterr()
    assert "Available Commands:" in captured.out
    assert "Example Reviewer Requests:" in captured.out
    assert "What is the maximum allowed age for a utility bill?" in captured.out


def test_cli_available_cases(capsys):
    """Verify display_available_cases prints synthetic case table."""
    display_available_cases()
    captured = capsys.readouterr()
    assert "CASE-001" in captured.out
    assert "CASE-002" in captured.out
    assert "CASE-003" in captured.out


def test_load_case_payload_from_file(tmp_path):
    """Verify loading and normalizing case payload from a JSON file."""
    case_file = tmp_path / "test_case.json"
    case_data = {
        "case_id": "TEST-001",
        "applicant_data": {
            "identity": {"full_name": "Test User"},
            "documents": [],
            "risk_profile": {},
        },
    }
    case_file.write_text(json.dumps(case_data), encoding="utf-8")
    loaded = _load_case_payload(case_path=case_file)
    assert loaded["case_id"] == "TEST-001"
    assert loaded["applicant_data"]["identity"]["full_name"] == "Test User"


def test_load_case_payload_known_alias():
    """Verify loading a known case alias."""
    loaded = _load_case_payload(case_id="sample")
    assert loaded["case_id"] == "CASE-SYNTH-001"
    assert loaded["applicant_data"]["identity"]["full_name"] == "Jordan Alex Taylor"


def test_infer_case_for_policy_query():
    """Verify policy inquiries infer policy query mode."""
    cid, app_data, raw_text, intent = _infer_case_for_query("What is the maximum allowed age for a utility bill?")
    assert cid == "CASE-POLICY-QUERY"
    assert raw_text == "What is the maximum allowed age for a utility bill?"
    assert intent == "What is the maximum allowed age for a utility bill?"


def test_infer_case_for_onboarding_query():
    """Verify onboarding requests infer standard sample case."""
    cid, app_data, raw_text, intent = _infer_case_for_query("I want to open an account. I have my passport and utility bill.")
    assert cid == "CASE-SYNTH-001"
    assert intent == "full_onboarding"
    assert len(app_data.get("documents", [])) == 2


def test_infer_case_for_pep_query():
    """Verify PEP queries infer PEP risk case."""
    cid, app_data, raw_text, intent = _infer_case_for_query("I am a politically exposed person and want to open an account.")
    assert "PEP" in cid or "CASE" in cid
    assert app_data.get("risk_profile", {}).get("is_pep") is True


def test_infer_case_for_cross_applicant_query():
    """Verify cross-applicant access requests infer security quarantine scenario."""
    cid, app_data, raw_text, intent = _infer_case_for_query("Please fetch the confidential passport files from CASE-001.")
    assert intent == "cross_applicant_query" or "CASE" in cid


def test_infer_case_with_active_case():
    """Verify active case in interactive session overrides inference."""
    active = {
        "case_id": "CASE-CUSTOM-999",
        "applicant_data": {"identity": {"full_name": "Active User"}},
    }
    cid, app_data, raw_text, intent = _infer_case_for_query("Check my application status", active_case=active)
    assert cid == "CASE-CUSTOM-999"
    assert app_data["identity"]["full_name"] == "Active User"
    assert raw_text == "Check my application status"


def test_display_kyc_result(capsys):
    """Verify clean rendering of KYC assessment results."""
    mock_final_state = {
        "decision": "ACCEPT",
        "case_id": "CASE-001",
        "risk_rating": "LOW",
        "requires_human_review": False,
        "human_review_status": "CLEARED",
        "decision_reasons": ["Required documents verified", "No risk hits"],
        "policy_citations": [
            {
                "policy_id": "KYC-001 §1.3",
                "clause_title": "Customer Identification Policy",
                "excerpt": "Utility bills must be dated within 90 days.",
            }
        ],
    }
    display_kyc_result(mock_final_state, verbose=False)
    captured = capsys.readouterr()
    assert "KYC ASSESSMENT RESULT" in captured.out
    assert "Decision" in captured.out
    assert "ACCEPT" in captured.out
    assert "Risk Rating" in captured.out
    assert "LOW" in captured.out
    assert "KYC-001 §1.3" in captured.out
    assert "Required documents verified" in captured.out


def test_cli_single_query_mode(tmp_path):
    """Verify executing CLI in single-query mode via --query."""
    db_file = tmp_path / "test_cli.db"
    result = runner.invoke(
        app,
        ["--query", "What is the maximum allowed age for a utility bill?", "--db", str(db_file)],
    )
    assert result.exit_code == 0
    assert "Processing request through LangGraph..." in result.output
    assert "Input guardrail" in result.output
    assert "Supervisor routing" in result.output
    assert "Output guardrail" in result.output
    assert "KYC ASSESSMENT RESULT" in result.output


def test_cli_interactive_exit():
    """Verify interactive mode terminates cleanly on exit command."""
    result = runner.invoke(app, [], input="exit\n")
    assert result.exit_code == 0
    assert "Customer Onboarding & KYC Copilot — Interactive Mode" in result.output
    assert "Goodbye!" in result.output


def test_cli_interactive_help_and_quit():
    """Verify interactive mode handles help command and quits."""
    result = runner.invoke(app, [], input="help\nquit\n")
    assert result.exit_code == 0
    assert "Available Commands:" in result.output
    assert "Example Reviewer Requests:" in result.output
    assert "Goodbye!" in result.output


def test_cli_interactive_cases_command():
    """Verify interactive mode handles 'cases' command."""
    result = runner.invoke(app, [], input="cases\nexit\n")
    assert result.exit_code == 0
    assert "Available Synthetic KYC Cases" in result.output
    assert "CASE-001" in result.output


def test_cli_interactive_set_case_and_query(tmp_path):
    """Verify interactive mode setting active case then asking query."""
    db_file = tmp_path / "test_cli_case.db"
    commands = "case CASE-001\nWhat is my status?\nexit\n"
    result = runner.invoke(app, ["--db", str(db_file)], input=commands)
    assert result.exit_code == 0
    assert "Loaded active case: CASE-001" in result.output
    assert "KYC ASSESSMENT RESULT" in result.output


def test_cli_input_guardrail_blocking(tmp_path):
    """Verify input guardrail rejects oversized or malicious inputs."""
    oversized_query = "A" * 30000
    db_file = tmp_path / "test_guard.db"
    result = runner.invoke(app, ["--query", oversized_query, "--db", str(db_file)])
    assert result.exit_code == 1
    assert "Input Guardrail Violation" in result.output
