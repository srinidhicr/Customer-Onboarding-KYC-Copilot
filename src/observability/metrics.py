"""Golden Signals computation from committed runtime evidence.

Every value produced here is derived from artifacts that repository code wrote
during real execution:

  - ``traces/phoenix_spans.parquet``  – OpenTelemetry/OpenInference spans exported
    by :mod:`src.observability.tracing` (latency, span tree, token counts).
  - ``logs/tool_calls.jsonl``         – MCP and RAG tool telemetry written by
    :mod:`src.tools.tool_logging`.
  - ``reports/eval_report.json``      – DeepEval/Gemini evaluation results written
    by :mod:`src.evaluation.runner`.

Nothing is estimated from memory or hard-coded, with the single documented
exception of the published Gemini token price list used to convert measured token
counts into an estimated cost.
"""

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

try:
    import pandas as pd
except (ImportError, Exception):
    pd = None

from src.config import settings

logger = logging.getLogger(__name__)

# Published Google Gemini list prices (USD per 1M tokens) used only to convert
# measured token counts into an estimated cost. Update alongside the price list.
GEMINI_PRICING_USD_PER_MTOK: Dict[str, Dict[str, float]] = {
    "gemini-2.5-flash": {"input": 0.30, "output": 2.50},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40},
    "gemini-2.5-pro": {"input": 1.25, "output": 10.00},
}
DEFAULT_PRICING = {"input": 0.30, "output": 2.50}

# Span names that represent a whole case execution (trace roots).
ROOT_SPAN_NAMES = {"kyc_evaluation_case", "kyc_trace_case", "LangGraph"}

# LangGraph node spans, i.e. the agentic steps of the graph.
AGENT_SPAN_NAMES = {
    "supervisor",
    "document_agent",
    "risk_agent",
    "policy_agent",
    "decision_aggregator",
    "human_review_gate",
}


def percentile(values: Iterable[float], pct: float) -> Optional[float]:
    """Linear-interpolated percentile over a sample, or None when empty."""
    data = sorted(float(v) for v in values)
    if not data:
        return None
    if len(data) == 1:
        return round(data[0], 2)
    rank = (pct / 100.0) * (len(data) - 1)
    low = int(rank)
    high = min(low + 1, len(data) - 1)
    weight = rank - low
    return round(data[low] * (1 - weight) + data[high] * weight, 2)


def _span_kind(attributes: Dict[str, Any]) -> str:
    """OpenInference span kind for a span, uppercased ('LLM', 'TOOL', ...)."""
    return str(attributes.get("openinference.span.kind", "")).upper()


def load_spans(parquet_path: Optional[Path] = None) -> pd.DataFrame:
    """Load the exported span table and decode its JSON attribute column."""
    path = parquet_path or (settings.TRACES_DIR / "phoenix_spans.parquet")
    if not path.exists():
        raise FileNotFoundError(
            f"Trace evidence not found at {path}. Run scripts/generate_traces.py "
            f"or scripts/run_evaluation.py first."
        )

    df = pd.read_parquet(path)
    if df.empty:
        return df

    def _decode(raw: Any) -> Dict[str, Any]:
        try:
            decoded = json.loads(raw) if isinstance(raw, str) else (raw or {})
            return decoded if isinstance(decoded, dict) else {}
        except (TypeError, ValueError):
            return {}

    df = df.copy()
    df["attrs"] = df["attributes"].map(_decode)
    df["kind"] = df["attrs"].map(_span_kind)
    return df


def load_tool_calls(log_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load machine-generated tool telemetry records."""
    path = log_path or (settings.LOGS_DIR / "tool_calls.jsonl")
    records: List[Dict[str, Any]] = []
    if not path.exists():
        logger.warning(f"Tool call log not found at {path}")
        return records

    with open(path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except ValueError:
                logger.warning(f"Skipping malformed tool_calls.jsonl line {line_no}")
    return records


def load_eval_report(report_path: Optional[Path] = None) -> Dict[str, Any]:
    """Load the machine-generated evaluation report, or an empty dict."""
    path = report_path or (settings.REPORTS_DIR / "eval_report.json")
    if not path.exists():
        logger.warning(f"Evaluation report not found at {path}")
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        logger.warning(f"Evaluation report at {path} is not valid JSON")
        return {}


def compute_latency_signals(spans: pd.DataFrame) -> Dict[str, Any]:
    """Latency percentiles for end-to-end runs, thinking, acting and per agent."""
    if spans.empty:
        return {
            "runs_observed": 0,
            "p50_latency_ms": None,
            "p95_latency_ms": None,
            "thinking_latency_ms": None,
            "acting_latency_ms": None,
            "latency_by_agent_ms": {},
        }

    roots = spans[spans["name"].isin(ROOT_SPAN_NAMES) & spans["parent_id"].isna()]
    if roots.empty:
        roots = spans[spans["parent_id"].isna()]

    llm_spans = spans[spans["kind"] == "LLM"]
    acting_spans = spans[spans["kind"].isin(["TOOL", "RETRIEVER"])]

    latency_by_agent: Dict[str, Any] = {}
    for agent in sorted(AGENT_SPAN_NAMES):
        agent_spans = spans[spans["name"] == agent]
        if agent_spans.empty:
            continue
        durations = agent_spans["duration_ms"].tolist()
        latency_by_agent[agent] = {
            "invocations": len(durations),
            "p50_ms": percentile(durations, 50),
            "p95_ms": percentile(durations, 95),
            "mean_ms": round(sum(durations) / len(durations), 2),
        }

    return {
        "runs_observed": int(len(roots)),
        "p50_latency_ms": percentile(roots["duration_ms"].tolist(), 50),
        "p95_latency_ms": percentile(roots["duration_ms"].tolist(), 95),
        "thinking_latency_ms": {
            "llm_spans": int(len(llm_spans)),
            "p50_ms": percentile(llm_spans["duration_ms"].tolist(), 50),
            "p95_ms": percentile(llm_spans["duration_ms"].tolist(), 95),
            "total_ms": round(float(llm_spans["duration_ms"].sum()), 2),
        },
        "acting_latency_ms": {
            "tool_and_retriever_spans": int(len(acting_spans)),
            "p50_ms": percentile(acting_spans["duration_ms"].tolist(), 50),
            "p95_ms": percentile(acting_spans["duration_ms"].tolist(), 95),
            "total_ms": round(float(acting_spans["duration_ms"].sum()), 2),
        },
        "latency_by_agent_ms": latency_by_agent,
    }


def compute_tool_signals(tool_calls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Per-tool latency and error rate from logs/tool_calls.jsonl."""
    by_tool: Dict[str, List[float]] = {}
    errors: Dict[str, int] = {}

    for record in tool_calls:
        tool = str(record.get("tool_name", "unknown"))
        by_tool.setdefault(tool, []).append(float(record.get("latency_ms", 0.0)))
        if str(record.get("status", "success")).lower() != "success":
            errors[tool] = errors.get(tool, 0) + 1

    all_latencies = [lat for lats in by_tool.values() for lat in lats]
    per_tool = {
        tool: {
            "calls": len(lats),
            "errors": errors.get(tool, 0),
            "p50_ms": percentile(lats, 50),
            "p95_ms": percentile(lats, 95),
        }
        for tool, lats in sorted(by_tool.items())
    }

    total_errors = sum(errors.values())
    return {
        "total_calls": len(all_latencies),
        "total_errors": total_errors,
        "error_rate": round(total_errors / len(all_latencies), 4) if all_latencies else None,
        "p50_ms": percentile(all_latencies, 50),
        "p95_ms": percentile(all_latencies, 95),
        "by_tool": per_tool,
    }


# Characters per token used only when the instrumentation reports no token counts.
# Roughly correct for English prompts; the source is always labelled in the output.
CHARS_PER_TOKEN_ESTIMATE = 4


def _payload_chars(attrs: Dict[str, Any]) -> tuple:
    """Prompt and completion character counts from an LLM span's payload."""
    prompt_chars = 0
    for key, value in attrs.items():
        if key.startswith("llm.input_messages.") and key.endswith(".message.content"):
            prompt_chars += len(str(value))
    if not prompt_chars:
        prompt_chars = len(str(attrs.get("input.value", "")))

    completion_chars = 0
    for key, value in attrs.items():
        if key.startswith("llm.output_messages.") and key.endswith(".message.content"):
            completion_chars += len(str(value))
    if not completion_chars:
        completion_chars = len(str(attrs.get("output.value", "")))

    return prompt_chars, completion_chars


def compute_token_and_cost_signals(spans: pd.DataFrame, model: str) -> Dict[str, Any]:
    """Token usage from LLM span attributes and the resulting estimated cost.

    Prefers the token counts reported by the instrumentation. When the provider
    integration does not surface usage metadata, the counts are derived from the
    span payload lengths instead and `token_source` says so, so an estimate is
    never presented as a measurement.
    """
    prompt_tokens = 0
    completion_tokens = 0
    reported_total = 0
    measured_calls = 0

    prompt_chars = 0
    completion_chars = 0
    llm_calls = 0

    if not spans.empty:
        for attrs in spans["attrs"]:
            has_counts = "llm.token_count.prompt" in attrs or "llm.token_count.total" in attrs
            is_llm = has_counts or str(attrs.get("openinference.span.kind", "")).upper() == "LLM"
            if not is_llm:
                continue

            llm_calls += 1
            if has_counts:
                measured_calls += 1
                prompt_tokens += int(attrs.get("llm.token_count.prompt", 0) or 0)
                completion_tokens += int(attrs.get("llm.token_count.completion", 0) or 0)
                reported_total += int(attrs.get("llm.token_count.total", 0) or 0)
            else:
                span_prompt_chars, span_completion_chars = _payload_chars(attrs)
                prompt_chars += span_prompt_chars
                completion_chars += span_completion_chars

    token_source = "instrumentation"
    if measured_calls == 0 and llm_calls > 0:
        token_source = "estimated_from_span_payloads"
        prompt_tokens = prompt_chars // CHARS_PER_TOKEN_ESTIMATE
        completion_tokens = completion_chars // CHARS_PER_TOKEN_ESTIMATE
    elif measured_calls < llm_calls and llm_calls > 0:
        token_source = "mixed_instrumentation_and_estimate"
        prompt_tokens += prompt_chars // CHARS_PER_TOKEN_ESTIMATE
        completion_tokens += completion_chars // CHARS_PER_TOKEN_ESTIMATE

    pricing = GEMINI_PRICING_USD_PER_MTOK.get(model, DEFAULT_PRICING)
    input_cost = prompt_tokens / 1_000_000 * pricing["input"]
    output_cost = completion_tokens / 1_000_000 * pricing["output"]

    return {
        "model": model,
        "llm_spans": llm_calls,
        "instrumented_llm_calls": measured_calls,
        "token_source": token_source,
        "input_tokens": prompt_tokens,
        "output_tokens": completion_tokens,
        "total_tokens": (
            reported_total
            if token_source == "instrumentation" and reported_total
            else prompt_tokens + completion_tokens
        ),
        "instrumented_total_tokens": reported_total,
        "pricing_usd_per_mtok": pricing,
        "estimated_cost_usd": round(input_cost + output_cost, 6),
        "estimated_input_cost_usd": round(input_cost, 6),
        "estimated_output_cost_usd": round(output_cost, 6),
        "cost_caveat": (
            "Cost is computed from published Gemini list prices, not billed usage. "
            "Only spans captured in this process are counted; the DeepEval judge "
            "calls Gemini outside the traced graph and is not included."
        ),
    }


def compute_quality_signals(eval_report: Dict[str, Any]) -> Dict[str, Any]:
    """Accuracy and hallucination signals taken from the evaluation report.

    DeepEval's ``HallucinationMetric`` reports an alignment score where 1.0 means
    the output contradicted none of the supplied context, so the hallucination
    rate is its complement.
    """
    summary = eval_report.get("summary", {})
    cases = eval_report.get("cases", []) or []
    total = summary.get("total_cases", 0) or 0
    passed = summary.get("passed_cases", 0) or 0

    # A case is only PASS when the judge also ran. Track the deterministic gate
    # separately so a quota-blocked judge does not read as a decision failure.
    deterministic_passed = sum(
        1 for c in cases
        if (c.get("deterministic_evaluation") or {}).get("status") == "SUCCESS"
    )
    graph_succeeded = sum(
        1 for c in cases
        if (c.get("graph_execution") or {}).get("status") == "SUCCESS"
    )

    halluc_avg = (summary.get("hallucination") or {}).get("average_score")
    halluc_rate = round(1.0 - float(halluc_avg), 4) if halluc_avg is not None else None

    return {
        "total_cases": total,
        "passed_cases": passed,
        "pass_rate": round(passed / total, 4) if total else None,
        "deterministic_passed_cases": deterministic_passed,
        "deterministic_pass_rate": round(deterministic_passed / total, 4) if total else None,
        "graph_success_cases": graph_succeeded,
        "accuracy": summary.get("decision_accuracy"),
        "decision_accuracy": summary.get("decision_accuracy"),
        "routing_accuracy": summary.get("routing_accuracy"),
        "human_review_accuracy": summary.get("human_review_accuracy"),
        "faithfulness_average": (summary.get("faithfulness") or {}).get("average_score"),
        "answer_relevancy_average": (summary.get("answer_relevancy") or {}).get("average_score"),
        "hallucination_alignment_average": halluc_avg,
        "hallucination_rate": halluc_rate,
        "llm_judge_coverage": summary.get("llm_judge_coverage", {}),
    }


def compute_golden_signals(
    parquet_path: Optional[Path] = None,
    tool_log_path: Optional[Path] = None,
    eval_report_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Assemble the full golden-signals record from committed evidence."""
    spans = load_spans(parquet_path)
    tool_calls = load_tool_calls(tool_log_path)
    eval_report = load_eval_report(eval_report_path)

    model = (eval_report.get("metadata") or {}).get("model") or settings.GEMINI_MODEL

    latency = compute_latency_signals(spans)
    tools = compute_tool_signals(tool_calls)
    tokens = compute_token_and_cost_signals(spans, model)
    quality = compute_quality_signals(eval_report)

    return {
        "metadata": {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "model": model,
            "llm_provider": "Google Gemini",
            "spans_analyzed": int(len(spans)),
            "tool_calls_analyzed": tools["total_calls"],
            "evidence_sources": {
                "traces": str(parquet_path or (settings.TRACES_DIR / "phoenix_spans.parquet")),
                "tool_calls": str(tool_log_path or (settings.LOGS_DIR / "tool_calls.jsonl")),
                "evaluation": str(eval_report_path or (settings.REPORTS_DIR / "eval_report.json")),
            },
            "evaluation_timestamp": (eval_report.get("metadata") or {}).get("timestamp"),
        },
        # Flat headline signals required by ARCHITECTURE.md section 34.
        "signals": {
            "p50_latency_ms": latency["p50_latency_ms"],
            "p95_latency_ms": latency["p95_latency_ms"],
            "thinking_latency_ms": (latency["thinking_latency_ms"] or {}).get("total_ms"),
            "acting_latency_ms": (latency["acting_latency_ms"] or {}).get("total_ms"),
            "tool_latency_p50_ms": tools["p50_ms"],
            "tool_latency_p95_ms": tools["p95_ms"],
            "input_tokens": tokens["input_tokens"],
            "output_tokens": tokens["output_tokens"],
            "total_tokens": tokens["total_tokens"],
            "token_source": tokens["token_source"],
            "estimated_cost_usd": tokens["estimated_cost_usd"],
            "accuracy": quality["accuracy"],
            "hallucination_rate": quality["hallucination_rate"],
        },
        "latency": latency,
        "tools": tools,
        "tokens_and_cost": tokens,
        "quality": quality,
    }


def write_golden_signals(
    output_path: Optional[Path] = None,
    parquet_path: Optional[Path] = None,
    tool_log_path: Optional[Path] = None,
    eval_report_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Compute golden signals and write them to reports/golden_signals.json."""
    destination = output_path or (settings.REPORTS_DIR / "golden_signals.json")
    destination.parent.mkdir(parents=True, exist_ok=True)

    signals = compute_golden_signals(parquet_path, tool_log_path, eval_report_path)
    with open(destination, "w", encoding="utf-8") as f:
        json.dump(signals, f, indent=2)

    logger.info(f"Golden signals written to {destination}")
    return signals


def build_dashboard_frame(signals: Dict[str, Any]) -> pd.DataFrame:
    """Flatten golden signals into the tidy rows backing the dashboard."""
    rows: List[Dict[str, Any]] = []

    def add(group: str, metric: str, value: Any, unit: str) -> None:
        if value is None:
            return
        rows.append({"group": group, "metric": metric, "value": value, "unit": unit})

    latency = signals.get("latency", {})
    add("end_to_end_latency", "p50", latency.get("p50_latency_ms"), "ms")
    add("end_to_end_latency", "p95", latency.get("p95_latency_ms"), "ms")

    for agent, stats in (latency.get("latency_by_agent_ms") or {}).items():
        add("latency_by_agent", agent, stats.get("p50_ms"), "ms")

    for tool, stats in (signals.get("tools", {}).get("by_tool") or {}).items():
        add("tool_latency", tool, stats.get("p50_ms"), "ms")

    tokens = signals.get("tokens_and_cost", {})
    add("token_usage", "input_tokens", tokens.get("input_tokens"), "tokens")
    add("token_usage", "output_tokens", tokens.get("output_tokens"), "tokens")
    add("cost", "estimated_cost_usd", tokens.get("estimated_cost_usd"), "usd")

    quality = signals.get("quality", {})
    add("evaluation", "decision_accuracy", quality.get("decision_accuracy"), "ratio")
    add("evaluation", "routing_accuracy", quality.get("routing_accuracy"), "ratio")
    add("evaluation", "human_review_accuracy", quality.get("human_review_accuracy"), "ratio")
    add("evaluation", "deterministic_pass_rate", quality.get("deterministic_pass_rate"), "ratio")
    add("evaluation", "faithfulness", quality.get("faithfulness_average"), "score")
    add("evaluation", "answer_relevancy", quality.get("answer_relevancy_average"), "score")
    add("evaluation", "hallucination_rate", quality.get("hallucination_rate"), "ratio")

    return pd.DataFrame(rows, columns=["group", "metric", "value", "unit"])
