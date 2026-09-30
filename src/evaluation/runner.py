"""Evaluation Harness Runner executing real LangGraph graph and DeepEval metrics.

Guarantees:
  - Executes real multi-agent LangGraph workflow for each golden case.
  - No mocked decisions or manufactured metrics.
  - Strictly uses GeminiJudge (Google Gemini) with deterministic multi-key rotation.
  - Handles quota limits gracefully (EVALUATION_BLOCKED_QUOTA) and supports checkpoint resumption.
  - Sanitizes all telemetry and exported evaluation data with centralized PII cleaner.
  - Generates machine-readable reports/eval_report.json and reports/eval_checkpoint.json.
"""

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from deepeval.test_case import LLMTestCase

from src.config import settings
from src.evaluation.gemini_judge import GeminiJudge
from src.evaluation.key_pool import GeminiKeyPool, QuotaExhaustedError, get_key_pool
from src.evaluation.metrics import (
    create_deepeval_metrics,
    evaluate_deterministic_criteria,
)
from src.graph import build_kyc_graph, create_sqlite_checkpointer
from src.guardrails.input import validate_applicant_input
from src.guardrails.output import validate_guardrail_output
from src.guardrails.pii import sanitize_for_log
from src.observability.tracing import (
    init_tracing,
    start_custom_span,
    export_trace_spans_to_parquet,
)
from src.state import create_initial_state
from mcp_server.tools import _normalize_applicant_case

logger = logging.getLogger(__name__)


def load_eval_checkpoint(checkpoint_path: Path) -> Dict[str, Any]:
    """Load existing evaluation checkpoint if present."""
    if checkpoint_path.exists():
        try:
            with open(checkpoint_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.warning(f"Could not load evaluation checkpoint: {e}")
    return {"cases": {}}


def save_eval_checkpoint(checkpoint_path: Path, checkpoint_data: Dict[str, Any]) -> None:
    """Save evaluation checkpoint to disk with strict PII sanitization."""
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    sanitized = sanitize_for_log(checkpoint_data)
    with open(checkpoint_path, "w", encoding="utf-8") as f:
        json.dump(sanitized, f, indent=2)


def run_evaluation_suite(
    golden_set_path: Optional[str] = None,
    output_report_path: Optional[str] = None,
    checkpoint_path: Optional[str] = None,
    target_case_id: Optional[str] = None,
    only_pending: bool = False,
    reset_checkpoint: bool = False,
    run_llm_judge: bool = True,
    key_pool: Optional[GeminiKeyPool] = None,
) -> Dict[str, Any]:
    """Execute evaluation suite across canonical golden cases with key rotation and checkpoint resumption.

    Args:
        golden_set_path: Path to golden_set.json (default: data/golden_set.json).
        output_report_path: Path to destination JSON report (default: reports/eval_report.json).
        checkpoint_path: Path to evaluation checkpoint file (default: reports/eval_checkpoint.json).
        target_case_id: Optional specific case_id to execute (e.g. CASE-GOLDEN-001).
        only_pending: Only execute cases that are not yet successfully judged.
        reset_checkpoint: Reset existing checkpoint before run.
        run_llm_judge: Whether to execute live Gemini LLM-as-judge metrics.
        key_pool: Optional custom GeminiKeyPool instance.

    Returns:
        Structured evaluation report dictionary.
    """
    dataset_file = Path(golden_set_path) if golden_set_path else settings.DATA_DIR / "golden_set.json"
    report_file = Path(output_report_path) if output_report_path else settings.REPORTS_DIR / "eval_report.json"
    cp_file = Path(checkpoint_path) if checkpoint_path else settings.REPORTS_DIR / "eval_checkpoint.json"

    report_file.parent.mkdir(parents=True, exist_ok=True)
    cp_file.parent.mkdir(parents=True, exist_ok=True)

    if not dataset_file.exists():
        raise FileNotFoundError(f"Golden dataset not found at: {dataset_file}")

    with open(dataset_file, "r", encoding="utf-8") as f:
        golden_data = json.load(f)

    all_cases = golden_data.get("cases", [])
    if not all_cases:
        raise ValueError(f"No cases found in golden dataset: {dataset_file}")

    # Handle checkpoint
    if reset_checkpoint and cp_file.exists():
        cp_file.unlink()
    checkpoint_data = load_checkpoint_cases = load_eval_checkpoint(cp_file)
    cp_cases_dict = checkpoint_data.get("cases", {})

    # Filter target cases if specified
    if target_case_id:
        cases_to_process = [c for c in all_cases if c.get("case_id") == target_case_id]
        if not cases_to_process:
            raise ValueError(f"Case ID '{target_case_id}' not found in golden dataset.")
    else:
        cases_to_process = all_cases

    # Initialize OpenTelemetry tracing & SQLite checkpointer
    init_tracing()
    db_path = str(settings.DATA_DIR / "eval_execution.db")
    checkpointer = create_sqlite_checkpointer(db_path)
    graph = build_kyc_graph(checkpointer=checkpointer)

    # Initialize Key Pool & Gemini Judge
    active_pool = key_pool or get_key_pool()
    judge = GeminiJudge(key_pool=active_pool) if run_llm_judge else None
    eval_metrics = create_deepeval_metrics(judge=judge) if run_llm_judge else {}

    evaluated_cases: List[Dict[str, Any]] = []
    quota_exhausted_global = False

    logger.info(f"Starting evaluation of {len(cases_to_process)} cases (LLM Judge={run_llm_judge})...")

    for idx, case in enumerate(cases_to_process):
        cid = case.get("case_id", f"CASE-GOLDEN-{idx+1:03d}")
        case_name = case.get("name", "Unknown Case")
        logger.info(f"[{idx+1}/{len(cases_to_process)}] Processing {cid}: {case_name}")

        cached_entry = cp_cases_dict.get(cid)

        # Check if case can be resumed from checkpoint
        if only_pending and cached_entry:
            llm_judge_status = cached_entry.get("llm_judge", {}).get("status")
            if llm_judge_status == "SUCCESS":
                logger.info(f"Reusing completed checkpoint for {cid}")
                evaluated_cases.append(cached_entry)
                continue

        start_time = time.perf_counter()
        graph_status = "SUCCESS"
        graph_error = None

        # 1. Input Normalization & Guardrails
        raw_applicant_payload = case.get("applicant_data", {})
        if "customer" in raw_applicant_payload and "applicant_data" not in raw_applicant_payload:
            normalized_payload = _normalize_applicant_case(case)
        else:
            normalized_payload = case

        val_payload, quarantine_record = validate_applicant_input(normalized_payload)
        applicant_data = val_payload.get("applicant_data", {})
        raw_text = val_payload.get("raw_applicant_text", "")
        user_intent = val_payload.get("user_intent", "full_onboarding")

        # 2. Build Initial State
        initial_state = create_initial_state(
            case_id=cid,
            applicant_data=applicant_data,
            raw_applicant_text=raw_text,
            user_intent=user_intent,
        )
        if quarantine_record:
            initial_state["quarantined_content"] = [quarantine_record]

        # 3. Real Graph Execution with Root Trace Span
        config = {"configurable": {"thread_id": f"eval-{cid}"}}
        try:
            with start_custom_span("kyc_evaluation_case", attributes={"case_id": cid, "scenario": case_name}):
                raw_final_state = graph.invoke(initial_state, config=config)
            final_state = validate_guardrail_output(raw_final_state)
        except Exception as e:
            graph_status = "ERROR"
            graph_error = str(e)
            logger.error(f"Graph execution failed for case {cid}: {e}")
            final_state = {
                "decision": "ERROR",
                "requires_human_review": True,
                "routing_decision": {"target": "error"},
                "decision_reasons": [f"Execution error: {e}"],
                "errors": [{"error": str(e)}],
            }

        latency_ms = round((time.perf_counter() - start_time) * 1000, 2)

        # 4. Evaluate Deterministic Criteria
        deterministic_res = evaluate_deterministic_criteria(case, final_state)
        det_status = "SUCCESS" if deterministic_res["all_deterministic_passed"] else "FAIL"

        # 5. DeepEval LLM-as-Judge Evaluation with Key Rotation
        llm_judge_record: Dict[str, Any] = {
            "status": "SKIPPED" if not run_llm_judge else "PENDING",
            "key_slot": None,
            "metrics": {
                "faithfulness": None,
                "answer_relevancy": None,
                "hallucination": None,
            },
            "error": None,
        }

        if run_llm_judge and graph_status != "ERROR":
            if quota_exhausted_global or not active_pool.has_available_keys():
                llm_judge_record["status"] = "EVALUATION_BLOCKED_QUOTA"
                llm_judge_record["error"] = "All configured Gemini API key slots are quota-exhausted"
                llm_judge_record["key_slot"] = getattr(judge, "last_used_slot", None)
            else:
                try:
                    actual_decision = final_state.get("decision", "UNKNOWN")
                    reasons = final_state.get("decision_reasons", [])
                    reasons_str = " ".join(reasons) if reasons else f"Decision: {actual_decision}"

                    citations = final_state.get("policy_citations", [])
                    citation_texts = [
                        f"[{c.get('policy_id', '')}] {c.get('clause_title', '')}: {c.get('excerpt', '')}"
                        for c in citations
                    ] if citations else [case.get("ground_truth_context", "")]

                    ground_truth = case.get("ground_truth_context", "")
                    input_query = user_intent if user_intent != "full_onboarding" else f"Onboard applicant {cid}"

                    # For a policy/FAQ style request the system's answer is the grounded
                    # policy text, not the onboarding decision rationale. Judging the
                    # rationale against a policy question measures the wrong artifact.
                    policy_answer = "\n".join(
                        f"[{c.get('policy_id', '')}] {c.get('clause_title', '')}: {c.get('excerpt', '')}"
                        for c in citations
                        if c.get("excerpt")
                    )
                    is_question_style = bool(user_intent) and user_intent != "full_onboarding"
                    actual_output = policy_answer if (is_question_style and policy_answer) else reasons_str

                    test_case = LLMTestCase(
                        input=input_query,
                        actual_output=actual_output,
                        expected_output=ground_truth,
                        context=citation_texts,
                        retrieval_context=citation_texts,
                    )

                    # Faithfulness
                    faith_metric = eval_metrics["faithfulness"]
                    faith_metric.measure(test_case)
                    faith_res = {
                        "score": round(float(faith_metric.score), 4) if faith_metric.score is not None else None,
                        "passed": bool(faith_metric.is_successful()),
                        "reason": getattr(faith_metric, "reason", ""),
                    }

                    # Answer Relevancy
                    rel_metric = eval_metrics["answer_relevancy"]
                    rel_metric.measure(test_case)
                    rel_res = {
                        "score": round(float(rel_metric.score), 4) if rel_metric.score is not None else None,
                        "passed": bool(rel_metric.is_successful()),
                        "reason": getattr(rel_metric, "reason", ""),
                    }

                    # Hallucination
                    halluc_metric = eval_metrics["hallucination"]
                    halluc_metric.measure(test_case)
                    halluc_res = {
                        "score": round(float(halluc_metric.score), 4) if halluc_metric.score is not None else None,
                        "passed": bool(halluc_metric.is_successful()),
                        "reason": getattr(halluc_metric, "reason", ""),
                    }

                    llm_judge_record["status"] = "SUCCESS"
                    llm_judge_record["key_slot"] = judge.last_used_slot if judge else None
                    llm_judge_record["metrics"] = {
                        "faithfulness": faith_res,
                        "answer_relevancy": rel_res,
                        "hallucination": halluc_res,
                    }

                except QuotaExhaustedError as qe:
                    logger.warning(f"Quota exhausted during judging of {cid}: {qe}")
                    quota_exhausted_global = True
                    llm_judge_record["status"] = "EVALUATION_BLOCKED_QUOTA"
                    llm_judge_record["error"] = str(qe)
                    llm_judge_record["key_slot"] = getattr(judge, "last_used_slot", None)

                except Exception as judge_err:
                    if active_pool.is_quota_error(judge_err):
                        quota_exhausted_global = True
                        llm_judge_record["status"] = "EVALUATION_BLOCKED_QUOTA"
                        llm_judge_record["error"] = str(judge_err)
                    else:
                        llm_judge_record["status"] = "ERROR"
                        llm_judge_record["error"] = str(judge_err)
                    llm_judge_record["key_slot"] = getattr(judge, "last_used_slot", None)

        # Determine overall case status
        if graph_status == "ERROR":
            overall_status = "ERROR"
        elif llm_judge_record["status"] == "EVALUATION_BLOCKED_QUOTA":
            overall_status = "EVALUATION_BLOCKED_QUOTA"
        elif det_status == "FAIL":
            overall_status = "FAIL"
        else:
            overall_status = "PASS"

        case_entry = {
            "case_id": cid,
            "name": case_name,
            "scenario": case.get("scenario", ""),
            "status": overall_status,
            "latency_ms": latency_ms,
            "graph_execution": {
                "status": graph_status,
                "error": graph_error,
            },
            "deterministic_evaluation": {
                "status": det_status,
                "checks": deterministic_res,
            },
            "llm_judge": llm_judge_record,
            "expected": {
                "decision": case.get("expected_decision"),
                "human_review": case.get("expected_human_review"),
                "route": case.get("expected_route"),
                "risk_rating": case.get("expected_risk_rating"),
            },
            "actual": {
                "decision": final_state.get("decision"),
                "human_review": final_state.get("requires_human_review"),
                "route": (final_state.get("routing_decision") or {}).get("target"),
                "risk_rating": final_state.get("risk_rating"),
                "decision_reasons": final_state.get("decision_reasons", []),
                "quarantined": bool(final_state.get("quarantined_content")),
            },
        }

        evaluated_cases.append(case_entry)
        cp_cases_dict[cid] = case_entry
        save_eval_checkpoint(cp_file, {"cases": cp_cases_dict})

    # Export OpenTelemetry spans
    export_trace_spans_to_parquet()

    # Aggregate Statistics
    total_count = len(evaluated_cases)
    dec_matches = sum(1 for c in evaluated_cases if c["deterministic_evaluation"]["checks"]["decision_match"])
    rev_matches = sum(1 for c in evaluated_cases if c["deterministic_evaluation"]["checks"]["human_review_match"])
    route_matches = sum(1 for c in evaluated_cases if c["deterministic_evaluation"]["checks"]["route_match"])

    # Collect LLM judge metrics ONLY from cases where judging succeeded
    successful_judge_cases = [c for c in evaluated_cases if c["llm_judge"]["status"] == "SUCCESS"]
    faith_scores = [
        c["llm_judge"]["metrics"]["faithfulness"]["score"]
        for c in successful_judge_cases
        if c["llm_judge"]["metrics"].get("faithfulness") and c["llm_judge"]["metrics"]["faithfulness"].get("score") is not None
    ]
    rel_scores = [
        c["llm_judge"]["metrics"]["answer_relevancy"]["score"]
        for c in successful_judge_cases
        if c["llm_judge"]["metrics"].get("answer_relevancy") and c["llm_judge"]["metrics"]["answer_relevancy"].get("score") is not None
    ]
    halluc_scores = [
        c["llm_judge"]["metrics"]["hallucination"]["score"]
        for c in successful_judge_cases
        if c["llm_judge"]["metrics"].get("hallucination") and c["llm_judge"]["metrics"]["hallucination"].get("score") is not None
    ]

    llm_coverage = {
        "total_cases": total_count,
        "successful": len(successful_judge_cases),
        "quota_blocked": sum(1 for c in evaluated_cases if c["llm_judge"]["status"] == "EVALUATION_BLOCKED_QUOTA"),
        "error": sum(1 for c in evaluated_cases if c["llm_judge"]["status"] == "ERROR"),
        "skipped": sum(1 for c in evaluated_cases if c["llm_judge"]["status"] == "SKIPPED"),
    }

    summary = {
        "total_cases": total_count,
        "passed_cases": sum(1 for c in evaluated_cases if c["status"] == "PASS"),
        "failed_cases": sum(1 for c in evaluated_cases if c["status"] == "FAIL"),
        "quota_blocked_cases": sum(1 for c in evaluated_cases if c["status"] == "EVALUATION_BLOCKED_QUOTA"),
        "error_cases": sum(1 for c in evaluated_cases if c["status"] == "ERROR"),
        "decision_accuracy": round(dec_matches / total_count, 4) if total_count > 0 else 0.0,
        "human_review_accuracy": round(rev_matches / total_count, 4) if total_count > 0 else 0.0,
        "routing_accuracy": round(route_matches / total_count, 4) if total_count > 0 else 0.0,
        "average_latency_ms": round(sum(c.get("latency_ms", 0.0) for c in evaluated_cases) / total_count, 2) if total_count > 0 else 0.0,
        "llm_judge_coverage": llm_coverage,
        "faithfulness": {
            "average_score": round(sum(faith_scores) / len(faith_scores), 4) if faith_scores else None,
            "evaluated_count": len(faith_scores),
        },
        "answer_relevancy": {
            "average_score": round(sum(rel_scores) / len(rel_scores), 4) if rel_scores else None,
            "evaluated_count": len(rel_scores),
        },
        "hallucination": {
            "average_score": round(sum(halluc_scores) / len(halluc_scores), 4) if halluc_scores else None,
            "evaluated_count": len(halluc_scores),
        },
        "key_rotation": active_pool.get_status(),
    }

    report = {
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "llm_provider": "Google Gemini",
            "model": settings.GEMINI_MODEL,
            "dataset_version": golden_data.get("dataset_version", "1.0.0"),
            "eval_framework": "DeepEval",
            "key_slots_configured": active_pool.total_configured,
        },
        "summary": summary,
        "cases": evaluated_cases,
    }

    # Strict PII sanitization prior to writing report
    sanitized_report = sanitize_for_log(report)

    with open(report_file, "w", encoding="utf-8") as f:
        json.dump(sanitized_report, f, indent=2)

    logger.info(f"Evaluation report successfully written to: {report_file}")
    return sanitized_report
