"""DeepEval Metrics Configuration and Deterministic Accuracy Evaluators.

Provides:
  1. DeepEval LLM-as-judge metrics (Faithfulness, Answer Relevancy, Hallucination) bound to GeminiJudge.
  2. Deterministic KYC decision, routing, and human-review gate validation.
"""

from typing import Any, Dict, List, Optional
from deepeval.metrics import (
    AnswerRelevancyMetric,
    FaithfulnessMetric,
    HallucinationMetric,
)
from deepeval.test_case import LLMTestCase

from src.evaluation.gemini_judge import GeminiJudge


def create_deepeval_metrics(
    judge: Optional[GeminiJudge] = None,
    faithfulness_threshold: float = 0.7,
    relevancy_threshold: float = 0.7,
    hallucination_threshold: float = 0.5,
) -> Dict[str, Any]:
    """Instantiate DeepEval metrics bound to the Gemini LLM judge."""
    evaluator = judge or GeminiJudge()
    return {
        "faithfulness": FaithfulnessMetric(
            threshold=faithfulness_threshold,
            model=evaluator,
            include_reason=True,
        ),
        "answer_relevancy": AnswerRelevancyMetric(
            threshold=relevancy_threshold,
            model=evaluator,
            include_reason=True,
        ),
        "hallucination": HallucinationMetric(
            threshold=hallucination_threshold,
            model=evaluator,
            include_reason=True,
        ),
    }


def evaluate_deterministic_criteria(
    expected: Dict[str, Any],
    actual: Dict[str, Any],
) -> Dict[str, Any]:
    """Evaluate exact-match deterministic business rules without LLM drift."""
    exp_decision = str(expected.get("expected_decision", "")).upper().strip()
    act_decision = str(actual.get("decision", "")).upper().strip()
    decision_match = (exp_decision == act_decision) if exp_decision else True

    exp_review = bool(expected.get("expected_human_review", False))
    act_review = bool(actual.get("requires_human_review", False))
    review_match = (exp_review == act_review)

    exp_route = str(expected.get("expected_route", "")).strip()
    routing_info = actual.get("routing_decision") or {}
    act_route = str(routing_info.get("target", "")).strip()
    route_match = (exp_route == act_route) if exp_route else True

    # A route that bypasses the Risk Screening Agent produces no rating at all;
    # the dataset asserts NOT_SCREENED for those cases rather than silently skipping.
    exp_risk = str(expected.get("expected_risk_rating") or "").upper().strip()
    raw_act_risk = actual.get("risk_rating")
    act_risk = "NOT_SCREENED" if raw_act_risk in (None, "") else str(raw_act_risk).upper().strip()
    risk_match = (exp_risk == act_risk) if exp_risk else True

    all_passed = decision_match and review_match and route_match and risk_match

    return {
        "decision_match": decision_match,
        "human_review_match": review_match,
        "route_match": route_match,
        "risk_rating_match": risk_match,
        "all_deterministic_passed": all_passed,
    }
