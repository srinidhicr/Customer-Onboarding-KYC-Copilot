"""Unit Tests for GeminiKeyPool, Quota Handling, and Evaluation Resumption.

Classification: Fast Suite (not integration)
Tests deterministic round-robin ordering, quota exhaustion, checkpoint resumption,
and credential hygiene without live Gemini API calls.
"""

import json
import os
import pytest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.evaluation.key_pool import GeminiKeyPool, QuotaExhaustedError
from src.evaluation.runner import (
    load_eval_checkpoint,
    save_eval_checkpoint,
    run_evaluation_suite,
)


# ─────────────────────────────────────────────────────────────────────────────
# 1. Single Key & Multi-Key Deterministic Rotation Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_key_pool_single_key():
    """Verify single-key configuration rotates deterministically on slot 1."""
    pool = GeminiKeyPool(keys=["fake-gemini-key-single"])
    assert pool.total_configured == 1
    assert pool.has_available_keys() is True

    slots_chosen = []
    for _ in range(5):
        slot, key = pool.get_next_key()
        slots_chosen.append(slot)
        assert key == "fake-gemini-key-single"

    assert slots_chosen == [1, 1, 1, 1, 1]


def test_key_pool_deterministic_round_robin_5_keys():
    """Verify 5 keys rotate in strict deterministic round-robin order (1,2,3,4,5,1,2,3,4,5)."""
    fake_keys = [f"fake-key-slot-{i}" for i in range(1, 6)]
    pool = GeminiKeyPool(keys=fake_keys)
    assert pool.total_configured == 5

    slots_chosen = []
    keys_chosen = []
    for _ in range(10):
        slot, key = pool.get_next_key()
        slots_chosen.append(slot)
        keys_chosen.append(key)

    # Assert exact deterministic 1..5 sequence repeated twice
    assert slots_chosen == [1, 2, 3, 4, 5, 1, 2, 3, 4, 5]
    assert keys_chosen == fake_keys + fake_keys


def test_key_pool_ignores_empty_and_placeholder_keys():
    """Verify empty and placeholder keys are filtered out during pool construction."""
    pool = GeminiKeyPool(keys=["", "   ", "your_gemini_api_key_here", "valid-fake-key-1"])
    assert pool.total_configured == 1
    slot, key = pool.get_next_key()
    assert slot == 1
    assert key == "valid-fake-key-1"


# ─────────────────────────────────────────────────────────────────────────────
# 2. Quota Handling & Exhaustion Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_key_pool_quota_exhaustion_rotation():
    """Verify exhausted key slots are skipped and unexhausted slots continue to serve."""
    fake_keys = ["fake-key-1", "fake-key-2", "fake-key-3"]
    pool = GeminiKeyPool(keys=fake_keys)

    # 1. First request gets slot 1
    slot1, _ = pool.get_next_key()
    assert slot1 == 1

    # 2. Simulate slot 1 hitting 429 quota exhaustion
    pool.mark_quota_exhausted(1, reason="HTTP 429 Resource Exhausted")
    assert pool.has_available_keys() is True

    # 3. Subsequent requests must rotate only among available slots (2, 3)
    slots = [pool.get_next_key()[0] for _ in range(4)]
    assert 1 not in slots
    assert set(slots) == {2, 3}


def test_key_pool_all_keys_exhausted_raises_quota_error():
    """Verify QuotaExhaustedError is raised when all key slots are exhausted."""
    pool = GeminiKeyPool(keys=["fake-key-1", "fake-key-2"])
    pool.mark_quota_exhausted(1, "429")
    pool.mark_quota_exhausted(2, "429")

    assert pool.has_available_keys() is False
    with pytest.raises(QuotaExhaustedError) as exc_info:
        pool.get_next_key()
    assert "quota-exhausted" in str(exc_info.value).lower()


def test_is_quota_error_detection():
    """Verify is_quota_error correctly identifies 429 and RESOURCE_EXHAUSTED messages."""
    assert GeminiKeyPool.is_quota_error(Exception("429 Resource has been exhausted")) is True
    assert GeminiKeyPool.is_quota_error(Exception("generate_content_free_tier_requests")) is True
    assert GeminiKeyPool.is_quota_error(Exception("Rate limit exceeded")) is True
    assert GeminiKeyPool.is_quota_error(ValueError("Invalid syntax")) is False


# ─────────────────────────────────────────────────────────────────────────────
# 3. Secret Hygiene Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_key_pool_status_credential_hygiene():
    """Verify get_status() exposes safe telemetry and never contains secret API key strings."""
    secret_keys = ["SECRET_GEMINI_KEY_AAA", "SECRET_GEMINI_KEY_BBB"]
    pool = GeminiKeyPool(keys=secret_keys)
    pool.get_next_key()
    status = pool.get_status()

    status_str = json.dumps(status)
    for secret in secret_keys:
        assert secret not in status_str

    assert status["configured_slots"] == 2
    assert 1 in status["requests_by_slot"]


# ─────────────────────────────────────────────────────────────────────────────
# 4. Checkpoint & Resumption Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_evaluation_checkpoint_save_and_load(tmp_path):
    """Verify evaluation checkpoint correctly serializes and deserializes case statuses."""
    cp_file = tmp_path / "eval_checkpoint.json"
    data = {
        "cases": {
            "CASE-GOLDEN-001": {
                "case_id": "CASE-GOLDEN-001",
                "status": "PASS",
                "graph_execution": {"status": "SUCCESS"},
                "deterministic_evaluation": {"status": "SUCCESS"},
                "llm_judge": {
                    "status": "SUCCESS",
                    "key_slot": 1,
                    "metrics": {"faithfulness": {"score": 0.95, "passed": True}},
                },
            }
        }
    }
    save_eval_checkpoint(cp_file, data)
    assert cp_file.exists()

    loaded = load_eval_checkpoint(cp_file)
    assert "CASE-GOLDEN-001" in loaded["cases"]
    assert loaded["cases"]["CASE-GOLDEN-001"]["llm_judge"]["status"] == "SUCCESS"


# ─────────────────────────────────────────────────────────────────────────────
# 5. Deterministic-Only Evaluation Mode Test
# ─────────────────────────────────────────────────────────────────────────────

def test_deterministic_only_evaluation_suite(tmp_path):
    """Verify deterministic-only mode executes real graph without making any Gemini judge calls."""
    report_file = tmp_path / "eval_report.json"
    cp_file = tmp_path / "eval_checkpoint.json"

    # Run single case in deterministic-only mode
    report = run_evaluation_suite(
        target_case_id="CASE-GOLDEN-001",
        output_report_path=str(report_file),
        checkpoint_path=str(cp_file),
        run_llm_judge=False,
    )

    assert report_file.exists()
    assert report["summary"]["total_cases"] == 1
    assert report["summary"]["llm_judge_coverage"]["skipped"] == 1
    assert report["summary"]["llm_judge_coverage"]["successful"] == 0

    case_res = report["cases"][0]
    assert case_res["graph_execution"]["status"] == "SUCCESS"
    assert case_res["deterministic_evaluation"]["status"] == "SUCCESS"
    assert case_res["llm_judge"]["status"] == "SKIPPED"
    assert case_res["llm_judge"]["metrics"]["faithfulness"] is None
