"""Evaluation Script for KYC Copilot with Deterministic Key Pool and Quota Recovery.

Executes the real application path for the 12 canonical golden evaluation cases:
  1. Loads dataset from data/golden_set.json.
  2. Runs each case through the real LangGraph multi-agent system with MCP and RAG.
  3. Evaluates deterministic decision rules and DeepEval metrics using GeminiJudge with key rotation.
  4. Manages checkpoint state (reports/eval_checkpoint.json) and exports reports/eval_report.json.
"""

import argparse
import json
import os
import sys
from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Ensure Phoenix working dir stays within workspace
os.environ["PHOENIX_WORKING_DIR"] = str(PROJECT_ROOT / "data" / "phoenix")

from src.config import settings
from src.evaluation.key_pool import get_key_pool
from src.evaluation.runner import run_evaluation_suite

console = Console()


def main():
    parser = argparse.ArgumentParser(description="Run KYC Copilot Evaluation Suite.")
    parser.add_argument(
        "--dataset",
        type=str,
        default=str(settings.DATA_DIR / "golden_set.json"),
        help="Path to golden evaluation dataset JSON.",
    )
    parser.add_argument(
        "--report",
        type=str,
        default=str(settings.REPORTS_DIR / "eval_report.json"),
        help="Path to destination evaluation report JSON.",
    )
    parser.add_argument(
        "--checkpoint",
        type=str,
        default=str(settings.REPORTS_DIR / "eval_checkpoint.json"),
        help="Path to evaluation checkpoint JSON.",
    )
    parser.add_argument(
        "--case",
        type=str,
        default=None,
        help="Run evaluation for a single case ID (e.g. CASE-GOLDEN-001).",
    )
    parser.add_argument(
        "--only-pending",
        action="store_true",
        help="Only evaluate cases that have not yet completed successfully.",
    )
    parser.add_argument(
        "--reset-checkpoint",
        action="store_true",
        help="Reset existing evaluation checkpoint before starting.",
    )
    parser.add_argument(
        "--deterministic-only",
        "--no-judge",
        action="store_true",
        help="Execute deterministic evaluation only (no Gemini LLM-as-judge calls).",
    )
    args = parser.parse_args()

    key_pool = get_key_pool()
    pool_status = key_pool.get_status()

    console.print("[bold blue]=== Starting KYC Copilot Evaluation Suite ===[/bold blue]")
    console.print(f"Dataset: [cyan]{args.dataset}[/cyan]")
    console.print(f"Report Destination: [cyan]{args.report}[/cyan]")
    console.print(f"Checkpoint File: [cyan]{args.checkpoint}[/cyan]")
    console.print(f"Deterministic Only: [yellow]{args.deterministic_only}[/yellow]")
    console.print(f"Key Pool Configured Slots: [green]{pool_status['configured_slots']}[/green] (Model: {settings.GEMINI_MODEL})\n")

    report = run_evaluation_suite(
        golden_set_path=args.dataset,
        output_report_path=args.report,
        checkpoint_path=args.checkpoint,
        target_case_id=args.case,
        only_pending=args.only_pending,
        reset_checkpoint=args.reset_checkpoint,
        run_llm_judge=(not args.deterministic_only),
        key_pool=key_pool,
    )

    summary = report.get("summary", {})
    cases = report.get("cases", [])
    coverage = summary.get("llm_judge_coverage", {})

    # Display per-case results table
    table = Table(title="Golden Evaluation Case Results", show_header=True, header_style="bold magenta")
    table.add_column("Case ID", style="cyan", width=16)
    table.add_column("Scenario", width=24)
    table.add_column("Graph", justify="center", width=10)
    table.add_column("Deterministic", justify="center", width=14)
    table.add_column("LLM Judge", justify="center", width=22)
    table.add_column("Slot", justify="center", width=6)
    table.add_column("Faithfulness", justify="center", width=12)
    table.add_column("Relevancy", justify="center", width=12)
    table.add_column("Latency", justify="right", width=10)

    for c in cases:
        graph_st = c.get("graph_execution", {}).get("status", "N/A")
        graph_str = "[green]OK[/green]" if graph_st == "SUCCESS" else "[red]ERR[/red]"

        det_st = c.get("deterministic_evaluation", {}).get("status", "N/A")
        det_str = "[green]PASS[/green]" if det_st == "SUCCESS" else "[red]FAIL[/red]"

        judge_st = c.get("llm_judge", {}).get("status", "N/A")
        if judge_st == "SUCCESS":
            judge_str = "[green]SUCCESS[/green]"
        elif judge_st == "EVALUATION_BLOCKED_QUOTA":
            judge_str = "[yellow]BLOCKED_QUOTA[/yellow]"
        elif judge_st == "SKIPPED":
            judge_str = "[dim]SKIPPED[/dim]"
        else:
            judge_str = f"[red]{judge_st}[/red]"

        slot_str = str(c.get("llm_judge", {}).get("key_slot") or "-")
        metrics_dict = c.get("llm_judge", {}).get("metrics", {}) or {}
        
        faith_val = metrics_dict.get("faithfulness")
        faith_score = f"{faith_val['score']:.2f}" if isinstance(faith_val, dict) and faith_val.get("score") is not None else "-"
        
        rel_val = metrics_dict.get("answer_relevancy")
        rel_score = f"{rel_val['score']:.2f}" if isinstance(rel_val, dict) and rel_val.get("score") is not None else "-"

        table.add_row(
            c.get("case_id", ""),
            c.get("name", "")[:24],
            graph_str,
            det_str,
            judge_str,
            slot_str,
            faith_score,
            rel_score,
            f"{c.get('latency_ms', 0.0):.0f}ms",
        )

    console.print(table)

    # Key pool telemetry
    key_rot = summary.get("key_rotation", {})
    reqs_str = ", ".join(f"Slot {k}: {v}" for k, v in key_rot.get("requests_by_slot", {}).items()) or "None"
    exhausted_str = ", ".join(f"Slot {s}" for s in key_rot.get("quota_exhausted_slots", [])) or "None"

    # Display summary statistics panel
    faith_avg = summary.get("faithfulness", {}).get("average_score")
    rel_avg = summary.get("answer_relevancy", {}).get("average_score")
    halluc_avg = summary.get("hallucination", {}).get("average_score")

    summary_text = (
        f"[bold]Total Cases:[/bold] {summary.get('total_cases', 0)}\n"
        f"[bold]Deterministic Decision Accuracy:[/bold] {summary.get('decision_accuracy', 0.0) * 100:.1f}%\n"
        f"[bold]Human Review Gate Accuracy:[/bold] {summary.get('human_review_accuracy', 0.0) * 100:.1f}%\n"
        f"[bold]Routing Accuracy:[/bold] {summary.get('routing_accuracy', 0.0) * 100:.1f}%\n"
        f"[bold]Average Latency:[/bold] {summary.get('average_latency_ms', 0.0)} ms\n\n"
        f"[bold]LLM Judge Coverage:[/bold] {coverage.get('successful', 0)}/{coverage.get('total_cases', 0)} Successful, "
        f"{coverage.get('quota_blocked', 0)} Quota-Blocked, {coverage.get('skipped', 0)} Skipped\n"
        f"[bold]Avg Faithfulness Score:[/bold] {faith_avg if faith_avg is not None else 'N/A'}\n"
        f"[bold]Avg Answer Relevancy Score:[/bold] {rel_avg if rel_avg is not None else 'N/A'}\n"
        f"[bold]Avg Hallucination Score:[/bold] {halluc_avg if halluc_avg is not None else 'N/A'}\n\n"
        f"[bold]Key Pool Telemetry:[/bold]\n"
        f"  • Requests by Slot: {reqs_str}\n"
        f"  • Quota-Exhausted Slots: {exhausted_str}"
    )
    console.print("\n", Panel(summary_text, title="[bold green]Evaluation Summary & Telemetry[/bold green]", expand=False))
    console.print(f"\n[bold green]✓ Report generated at:[/bold green] {args.report}")
    console.print(f"[bold green]✓ Checkpoint saved at:[/bold green] {args.checkpoint}\n")


if __name__ == "__main__":
    main()
