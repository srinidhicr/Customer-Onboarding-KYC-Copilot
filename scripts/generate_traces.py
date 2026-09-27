"""Trace Generator and Phoenix Exporter for KYC Copilot.

Executes the real application path for the 4 canonical synthetic test cases:
  1. CASE-SYNTH-001: Standard valid applicant (ACCEPT)
  2. CASE-SYNTH-002: Missing required documents (REQUEST_MORE)
  3. CASE-SYNTH-003: Politically Exposed Person (REFER)
  4. CASE-SYNTH-004: Sanctions matched applicant (REFER)

Exports all real runtime OpenTelemetry / Phoenix spans to:
  traces/phoenix_spans.parquet
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Set Phoenix working dir within workspace
os.environ["PHOENIX_WORKING_DIR"] = str(PROJECT_ROOT / "data" / "phoenix")

from rich.console import Console
from rich.table import Table

from src.config import settings
from src.guardrails.input import validate_applicant_input
from src.guardrails.output import validate_guardrail_output
from src.state import create_initial_state
from src.graph import build_kyc_graph, create_sqlite_checkpointer
from src.observability.tracing import (
    init_tracing,
    start_custom_span,
    export_trace_spans_to_parquet,
    get_captured_spans,
    clear_captured_spans,
)
from mcp_server.tools import _normalize_applicant_case

console = Console()

CANONICAL_CASES = [
    ("Standard Valid Applicant", PROJECT_ROOT / "data" / "sample_case.json", "ACCEPT"),
    ("Missing Documents Applicant", PROJECT_ROOT / "data" / "case_missing_docs.json", "REQUEST_MORE"),
    ("PEP High-Risk Applicant", PROJECT_ROOT / "data" / "case_pep_risk.json", "REFER"),
    ("Sanctions Watchlist Applicant", PROJECT_ROOT / "data" / "case_sanctions_risk.json", "REFER"),
]


def run_canonical_traces() -> Path:
    """Execute all canonical cases through the real LangGraph graph and export Parquet spans."""
    console.print("[bold blue]=== Starting Phoenix Trace Generation ===[/bold blue]")

    # 1. Initialize OpenTelemetry TracerProvider with OpenInference
    tracer_provider, exporter = init_tracing(force_reinit=True)
    clear_captured_spans()

    # 2. Build graph with persistent checkpointer
    db_path = str(settings.DATA_DIR / "trace_execution.db")
    checkpointer = create_sqlite_checkpointer(db_path)
    graph = build_kyc_graph(checkpointer=checkpointer)

    results: List[Dict[str, Any]] = []

    for name, case_path, expected_decision in CANONICAL_CASES:
        console.print(f"\n[cyan]Executing Case:[/cyan] {name} ({case_path.name})")

        with open(case_path, "r", encoding="utf-8") as f:
            raw_data: Dict[str, Any] = json.load(f)

        if "customer" in raw_data and "applicant_data" not in raw_data:
            case_data = _normalize_applicant_case(raw_data)
        else:
            case_data = raw_data

        # 1. Input Guardrail
        validated_payload, quarantine_record = validate_applicant_input(case_data)
        cid = validated_payload.get("case_id", "UNKNOWN-CASE")
        applicant_data = validated_payload.get("applicant_data", {})
        raw_text = validated_payload.get("raw_applicant_text", "")
        user_intent = validated_payload.get("user_intent", "full_onboarding")

        # 2. Initial State
        initial_state = create_initial_state(
            case_id=cid,
            applicant_data=applicant_data,
            raw_applicant_text=raw_text,
            user_intent=user_intent,
        )
        if quarantine_record:
            initial_state["quarantined_content"] = [quarantine_record]

        # 3. StateGraph Execution with root trace span for context correlation
        config = {"configurable": {"thread_id": f"trace-{cid}"}}
        with start_custom_span(
            "kyc_onboarding_case",
            attributes={"case_id": cid, "scenario": name, "user_intent": user_intent},
        ):
            raw_final_state = graph.invoke(initial_state, config=config)

        # 4. Output Guardrail
        final_state = validate_guardrail_output(raw_final_state)
        actual_decision = final_state.get("decision", "UNKNOWN")

        console.print(f"  → Decision: [bold]{actual_decision}[/bold] (Expected: {expected_decision})")
        results.append({
            "case_id": cid,
            "scenario": name,
            "decision": actual_decision,
            "expected": expected_decision,
            "human_review": final_state.get("requires_human_review", False),
            "risk_rating": final_state.get("risk_rating", "N/A"),
        })

    # 3. Export all captured spans to Parquet
    target_parquet = settings.TRACES_DIR / "phoenix_spans.parquet"
    df = export_trace_spans_to_parquet(str(target_parquet))

    # 4. Display Summary Table
    table = Table(title="Trace Generation Summary", show_header=True, header_style="bold magenta")
    table.add_column("Case ID", style="cyan")
    table.add_column("Scenario")
    table.add_column("Actual Decision")
    table.add_column("Expected")
    table.add_column("Human Review")

    for r in results:
        dec_color = "green" if r["decision"] == "ACCEPT" else "yellow" if r["decision"] == "REQUEST_MORE" else "red"
        table.add_row(
            r["case_id"],
            r["scenario"],
            f"[{dec_color}]{r['decision']}[/{dec_color}]",
            r["expected"],
            str(r["human_review"]),
        )

    console.print("\n", table)

    console.print(f"\n[bold green]✓ Successfully exported {len(df)} Phoenix spans to:[/bold green] {target_parquet}")
    console.print(f"  Unique Traces: {df['trace_id'].nunique() if not df.empty else 0}")
    console.print(f"  Unique Spans:  {df['span_id'].nunique() if not df.empty else 0}")

    return target_parquet


if __name__ == "__main__":
    run_canonical_traces()
