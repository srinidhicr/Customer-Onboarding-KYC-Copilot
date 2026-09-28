"""Evaluation package for KYC Copilot using DeepEval and Google Gemini LLM Judge."""

from src.evaluation.gemini_judge import GeminiJudge
from src.evaluation.key_pool import GeminiKeyPool, QuotaExhaustedError, get_key_pool
from src.evaluation.metrics import (
    create_deepeval_metrics,
    evaluate_deterministic_criteria,
)
from src.evaluation.runner import run_evaluation_suite

__all__ = [
    "GeminiJudge",
    "GeminiKeyPool",
    "QuotaExhaustedError",
    "get_key_pool",
    "create_deepeval_metrics",
    "evaluate_deterministic_criteria",
    "run_evaluation_suite",
]
