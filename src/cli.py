"""CLI entry point for Customer Onboarding & KYC Copilot."""

import json
from pathlib import Path
from typing import Any, Dict, Optional
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src import __version__
from src.config import settings
from src.guardrails.input import InputValidationError, validate_applicant_input
from src.guardrails.output import validate_guardrail_output
from src.state import create_initial_state
from src.graph import build_kyc_graph, create_sqlite_checkpointer
from src.observability.tracing import init_tracing, start_custom_span
from src.tools.mcp_client import mcp_get_applicant_case
from mcp_server.tools import _normalize_applicant_case

app = typer.Typer(
    name="kyc-copilot",
    help="Customer Onboarding & KYC Copilot — LangGraph Multi-Agent System",
    add_completion=False,
)
console = Console()


def version_callback(value: bool):
    if value:
        console.print(f"[bold green]KYC Copilot[/bold green] version: {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-v",
        help="Show version and exit.",
        callback=version_callback,
        is_eager=True,
    ),
):
    """Customer Onboarding & KYC Copilot CLI."""
    pass


@app.command(name="info")
def show_info():
    """Display environment configuration and paths."""
    console.print(f"[bold cyan]KYC Copilot v{__version__}[/bold cyan]")
    console.print(f"Environment: [yellow]{settings.ENVIRONMENT}[/yellow]")
    console.print(f"Gemini Model: [green]{settings.GEMINI_MODEL}[/green]")
    console.print(f"Base Directory: {settings.BASE_DIR}")
    console.print(f"Data Directory: {settings.DATA_DIR}")
    console.print(f"SQLite DB: {settings.SQLITE_DB_PATH}")


@app.command(name="run")
def run_case(
    case: Optional[Path] = typer.Option(
        None,
        "--case",
        "-c",
        help="Path to synthetic applicant case JSON file.",
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
    case_id: Optional[str] = typer.Option(
        None,
        "--case-id",
        "-i",
        help="Case identifier (e.g. CASE-001) to fetch via MCP get_applicant_case tool.",
    ),
    db_path: Optional[str] = typer.Option(
        None,
        "--db",
        help="Optional SQLite checkpoint database path override.",
    ),
):
    """Process a synthetic KYC applicant case through the multi-agent graph with guardrails."""
    if case_id:
        # Load through MCP client adapter over stdio transport
        try:
            case_data = mcp_get_applicant_case(case_id)
        except Exception as e:
            console.print(f"[bold red]Error fetching case:[/bold red] {e}")
            raise typer.Exit(code=1)
    elif case:
        try:
            with open(case, "r", encoding="utf-8") as f:
                raw_data: Dict[str, Any] = json.load(f)
            if "customer" in raw_data and "applicant_data" not in raw_data:
                case_data = _normalize_applicant_case(raw_data)
            else:
                case_data = raw_data
        except Exception as e:
            console.print(f"[bold red]Error reading case file:[/bold red] {e}")
            raise typer.Exit(code=1)
    else:
        console.print("[bold red]Error:[/bold red] Please specify either --case (-c) or --case-id (-i).")
        raise typer.Exit(code=1)

    init_tracing()

    # 1. INPUT GUARDRAIL VALIDATION
    try:
        validated_payload, quarantine_record = validate_applicant_input(case_data)
    except InputValidationError as ive:
        console.print(f"[bold red]Input Guardrail Violation:[/bold red] {ive}")
        raise typer.Exit(code=1)

    if quarantine_record:
        console.print(
            f"[yellow]⚠️ Input Guardrail Warning:[/yellow] Adversarial instruction detected & quarantined.\n"
            f"  Matched rules: {quarantine_record.get('matched_rules')}"
        )

    cid = validated_payload.get("case_id", "UNKNOWN-CASE")
    applicant_data = validated_payload.get("applicant_data", {})
    raw_text = validated_payload.get("raw_applicant_text", "")
    user_intent = validated_payload.get("user_intent", "full_onboarding")

    console.print(f"\n[bold blue]=== Processing KYC Case: {cid} ===[/bold blue]")

    # Create initial state
    initial_state = create_initial_state(
        case_id=cid,
        applicant_data=applicant_data,
        raw_applicant_text=raw_text,
        user_intent=user_intent,
    )
    if quarantine_record:
        initial_state["quarantined_content"] = [quarantine_record]

    # Initialize SQLite Checkpointer
    checkpointer = create_sqlite_checkpointer(db_path)
    graph = build_kyc_graph(checkpointer=checkpointer)

    # Execute graph with thread config and root trace span
    config = {"configurable": {"thread_id": cid}}
    with start_custom_span("kyc_onboarding_case", attributes={"case_id": cid, "user_intent": user_intent}):
        raw_final_state = graph.invoke(initial_state, config=config)

    # 2. OUTPUT GUARDRAIL ENFORCEMENT
    final_state = validate_guardrail_output(raw_final_state)

    # Render structured results
    decision = final_state.get("decision", "UNKNOWN")
    decision_color = "green" if decision == "ACCEPT" else "yellow" if decision == "REQUEST_MORE" else "red"

    table = Table(title=f"KYC Copilot Evaluation Result — {cid}", show_header=True, header_style="bold magenta")
    table.add_column("Property", style="dim", width=24)
    table.add_column("Value")

    table.add_row("Decision", f"[{decision_color} bold]{decision}[/{decision_color} bold]")
    table.add_row("Human Review Required", str(final_state.get("requires_human_review", False)))
    table.add_row("Human Review Status", str(final_state.get("human_review_status", "N/A")))
    table.add_row("Risk Rating", str(final_state.get("risk_rating", "N/A")))
    
    doc_res = final_state.get("doc_verification_result") or {}
    table.add_row("Doc Verification Status", str(doc_res.get("status", "N/A")))
    table.add_row("Missing Documents", ", ".join(doc_res.get("missing_documents", [])) or "None")

    routing = final_state.get("routing_decision") or {}
    table.add_row("Supervisor Target", str(routing.get("target", "N/A")))
    table.add_row("Execution Steps", str(final_state.get("step_count", 0)))

    console.print(table)

    reasons = final_state.get("decision_reasons", [])
    if reasons:
        reasons_text = "\n".join(f"• {r}" for r in reasons)
        console.print(Panel(reasons_text, title="Decision Rationale", expand=False))

    console.print(f"[bold green]✓ Checkpointed execution state to SQLite for case {cid}[/bold green]\n")


if __name__ == "__main__":
    app()
