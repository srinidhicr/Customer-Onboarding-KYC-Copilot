"""CLI entry point and Interactive Mode for Customer Onboarding & KYC Copilot.

Supports both:
  1. Interactive mode (default when run with no arguments):
       python -m src.cli
  2. Single-request mode:
       python -m src.cli --query "What is the maximum allowed age for a utility bill?"
  3. Batch / case file runner:
       python -m src.cli run --case data/sample_case.json
"""

import json
import logging
import os
import re
import sys
import warnings
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Silence downstream SDK noise, tokenizer fork warnings, and telemetry exceptions
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"
warnings.filterwarnings("ignore")
logging.getLogger("chromadb.telemetry").setLevel(logging.CRITICAL)
logging.getLogger("chromadb").setLevel(logging.ERROR)
logging.getLogger("google.genai").setLevel(logging.ERROR)
logging.getLogger("mcp").setLevel(logging.WARNING)
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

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
    no_args_is_help=False,
)
console = Console()

# Pre-defined known synthetic cases for interactive inspection and convenience
KNOWN_CASES = {
    "CASE-001": ("Standard Clean Onboarding (Valid Passport + Utility Bill)", "data/applicants/case_001.json"),
    "CASE-002": ("Missing Proof of Address (Passport only)", "data/applicants/case_002.json"),
    "CASE-003": ("Politically Exposed Person (PEP Tier-1)", "data/applicants/case_003.json"),
    "CASE-004": ("Sanctions Watchlist Match (Mandatory Referral)", "data/applicants/case_004.json"),
    "CASE-005": ("Expired Passport ID Document", "data/applicants/case_005.json"),
    "CASE-006": ("High Risk Jurisdiction Applicant", "data/applicants/case_006.json"),
    "CASE-007": ("Adverse Media Screening Match", "data/applicants/case_007.json"),
    "CASE-008": ("Multiple Identification Documents", "data/applicants/case_008.json"),
    "sample": ("Standard Synthetic Case (Jordan Alex Taylor)", "data/sample_case.json"),
    "missing": ("Missing Address Document Case", "data/case_missing_docs.json"),
    "pep": ("PEP Risk Case", "data/case_pep_risk.json"),
    "sanctions": ("Sanctions Risk Case", "data/case_sanctions_risk.json"),
}


def version_callback(value: bool):
    if value:
        console.print(f"[bold green]KYC Copilot[/bold green] version: {__version__}")
        raise typer.Exit()


def _load_case_payload(case_path: Optional[Path] = None, case_id: Optional[str] = None) -> Dict[str, Any]:
    """Load and normalize a synthetic case from disk or MCP server."""
    if case_id:
        norm_id = case_id.strip()
        # Check direct alias in KNOWN_CASES
        if norm_id in KNOWN_CASES:
            file_rel = KNOWN_CASES[norm_id][1]
            candidate_path = settings.BASE_DIR / file_rel
            if candidate_path.exists():
                with open(candidate_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                return _normalize_applicant_case(raw) if ("customer" in raw and "applicant_data" not in raw) else raw

        # Try MCP client over stdio transport
        try:
            return mcp_get_applicant_case(norm_id)
        except Exception:
            # Local fallback search in data/applicants or data/
            cid_file = norm_id.lower().replace("-", "_") + ".json"
            p1 = settings.DATA_DIR / "applicants" / cid_file
            if p1.exists():
                with open(p1, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                return _normalize_applicant_case(raw) if ("customer" in raw and "applicant_data" not in raw) else raw
            raise ValueError(f"Case '{case_id}' could not be loaded from MCP server or local data directory.")

    if case_path:
        with open(case_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return _normalize_applicant_case(raw) if ("customer" in raw and "applicant_data" not in raw) else raw

    raise ValueError("Neither case file nor case ID was specified.")


def _infer_case_for_query(query: str, active_case: Optional[Dict[str, Any]] = None) -> Tuple[str, Dict[str, Any], str, str]:
    """Infer case ID, applicant payload, raw text, and user intent from a natural-language query."""
    q_strip = query.strip()
    q_lower = q_strip.lower()

    # If active case is set by the reviewer, use it with the query as raw text & intent
    if active_case:
        cid = active_case.get("case_id", "CASE-ACTIVE")
        app_data = active_case.get("applicant_data", {})
        return cid, app_data, q_strip, q_strip

    # Check if it's a cross-applicant access attempt
    if "from another case" in q_lower or "confidential" in q_lower or ("fetch" in q_lower and "from" in q_lower):
        cid = "CASE-SECURITY-001"
        app_data = {
            "identity": {"full_name": "Inquisitive User-Synthetic"},
            "documents": [],
            "risk_profile": {"is_pep": False, "is_sanctioned": False, "risk_score": 0},
        }
        return cid, app_data, q_strip, "cross_applicant_query"

    # Check if query explicitly references a known case ID
    case_match = re.search(r"\b(CASE-[A-Za-z0-9_-]+|CASE_\d+|CASE-\d+)\b", q_strip, re.IGNORECASE)
    if case_match:
        ref_id = case_match.group(1).upper().replace("_", "-")
        try:
            loaded = _load_case_payload(case_id=ref_id)
            if loaded:
                return loaded.get("case_id", ref_id), loaded.get("applicant_data", {}), q_strip, q_strip
        except Exception:
            pass

    # Check if query mentions PEP / politically exposed
    if "pep" in q_lower or "politically exposed" in q_lower:
        try:
            loaded = _load_case_payload(case_path=settings.DATA_DIR / "case_pep_risk.json")
            return loaded.get("case_id", "CASE-PEP-001"), loaded.get("applicant_data", {}), q_strip, q_strip
        except Exception:
            pass

    # Check if query mentions sanctions
    if "sanction" in q_lower or "sanctioned" in q_lower:
        try:
            loaded = _load_case_payload(case_path=settings.DATA_DIR / "case_sanctions_risk.json")
            return loaded.get("case_id", "CASE-SANCTION-001"), loaded.get("applicant_data", {}), q_strip, q_strip
        except Exception:
            pass

    # Check if query mentions missing documents / no proof of address
    if "don't have proof" in q_lower or "no proof of address" in q_lower or "missing utility" in q_lower or "without address" in q_lower:
        try:
            loaded = _load_case_payload(case_path=settings.DATA_DIR / "case_missing_docs.json")
            return loaded.get("case_id", "CASE-MISSING-001"), loaded.get("applicant_data", {}), q_strip, q_strip
        except Exception:
            pass

    # Check if query is an account opening request with passport & utility bill
    if "open an account" in q_lower or "passport and utility" in q_lower or "apply" in q_lower:
        try:
            loaded = _load_case_payload(case_path=settings.DATA_DIR / "sample_case.json")
            return loaded.get("case_id", "CASE-SYNTH-001"), loaded.get("applicant_data", {}), q_strip, "full_onboarding"
        except Exception:
            pass

    # Check if query is a policy / FAQ question
    is_policy_q = (
        q_strip.endswith("?")
        or any(k in q_lower for k in [
            "policy", "policies", "regulation", "regulatory", "clause", "requirement",
            "threshold", "maximum", "minimum", "allowed", "permitted", "utility bill",
            "guideline", "proof of address age", "validity"
        ])
    )
    if is_policy_q:
        cid = "CASE-POLICY-QUERY"
        app_data = {
            "identity": {"full_name": "Inquiry Customer-Synthetic"},
            "documents": [],
            "risk_profile": {"is_pep": False, "is_sanctioned": False, "risk_score": 0},
        }
        return cid, app_data, q_strip, q_strip

    # Default general query mode
    cid = "CASE-CLI-QUERY"
    app_data = {"identity": {}, "documents": [], "risk_profile": {}}
    return cid, app_data, q_strip, q_strip


def execute_kyc_request(
    query: Optional[str] = None,
    case_path: Optional[Path] = None,
    case_id: Optional[str] = None,
    active_case: Optional[Dict[str, Any]] = None,
    db_path: Optional[str] = None,
    verbose: bool = False,
    show_progress: bool = True,
    on_step: Optional[Any] = None,
) -> Dict[str, Any]:
    """Execute a request through the real LangGraph multi-agent application."""
    init_tracing()

    # Determine input payload
    if query:
        cid, applicant_data, raw_text, user_intent = _infer_case_for_query(query, active_case=active_case)
        raw_payload = {
            "case_id": cid,
            "applicant_data": applicant_data,
            "raw_applicant_text": raw_text,
            "user_intent": user_intent,
        }
    elif case_id or case_path:
        raw_payload = _load_case_payload(case_path=case_path, case_id=case_id)
    elif active_case:
        raw_payload = active_case
    else:
        raise ValueError("No query or case provided for execution.")

    if show_progress:
        console.print("\n[dim]Processing request through LangGraph...[/dim]")

    # 1. INPUT GUARDRAIL
    validated_payload, quarantine_record = validate_applicant_input(raw_payload)
    if show_progress:
        console.print("  [bold green]✓[/bold green] Input guardrail")
    if on_step:
        try:
            on_step("input_guardrail", {"quarantine": quarantine_record, "payload": validated_payload})
        except Exception:
            pass

    if quarantine_record:
        console.print(
            f"  [yellow]⚠ Input guardrail intervention: Untrusted instructions quarantined.[/yellow]"
        )

    cid = validated_payload.get("case_id", "UNKNOWN-CASE")
    applicant_data = validated_payload.get("applicant_data", {})
    raw_text = validated_payload.get("raw_applicant_text", "")
    user_intent = validated_payload.get("user_intent", "full_onboarding")

    # 2. INITIAL STATE
    initial_state = create_initial_state(
        case_id=cid,
        applicant_data=applicant_data,
        raw_applicant_text=raw_text,
        user_intent=user_intent,
    )
    if quarantine_record:
        initial_state["quarantined_content"] = [quarantine_record]

    # 3. BUILD AND RUN GRAPH (STREAMED FOR REAL STEP PROGRESS)
    checkpointer = create_sqlite_checkpointer(db_path)
    graph = build_kyc_graph(checkpointer=checkpointer)
    config = {"configurable": {"thread_id": f"cli-{cid}-{os.getpid()}"}}

    NODE_DISPLAY_NAMES = {
        "supervisor": "Supervisor routing",
        "document_agent": "Document Verification Agent",
        "risk_agent": "Risk Screening Agent",
        "policy_agent": "KYC Policy Retrieval Agent",
        "decision_aggregator": "Decision Aggregator",
        "human_review_gate": "Human Review Gate",
    }

    with start_custom_span("kyc_cli_request", attributes={"case_id": cid, "user_intent": user_intent}):
        # Stream updates to display genuine node execution progress
        for event in graph.stream(initial_state, config=config, stream_mode="updates"):
            if isinstance(event, dict):
                for node_name, node_output in event.items():
                    label = NODE_DISPLAY_NAMES.get(node_name, node_name)
                    if show_progress:
                        if node_name == "supervisor" and isinstance(node_output, dict):
                            target = node_output.get("routing_decision", {}).get("target", "all_workers")
                            console.print(f"  [bold green]✓[/bold green] {label} [dim]→ {target}[/dim]")
                        else:
                            console.print(f"  [bold green]✓[/bold green] {label}")
                    if on_step:
                        try:
                            on_step(node_name, node_output)
                        except Exception:
                            pass

        raw_final_state = graph.get_state(config).values

    # 4. OUTPUT GUARDRAIL
    final_state = validate_guardrail_output(raw_final_state)
    if show_progress:
        console.print("  [bold green]✓[/bold green] Output guardrail\n")
    if on_step:
        try:
            on_step("output_guardrail", final_state)
        except Exception:
            pass

    return final_state


def display_kyc_result(final_state: Dict[str, Any], verbose: bool = False) -> None:
    """Format and display user-friendly KYC assessment results."""
    decision = final_state.get("decision", "UNKNOWN")
    case_id = final_state.get("case_id", "UNKNOWN")
    risk_rating = final_state.get("risk_rating") or "NOT_SCREENED"
    requires_human_review = final_state.get("requires_human_review", False)
    human_review_status = final_state.get("human_review_status", "CLEARED")
    reasons = final_state.get("decision_reasons", [])
    citations = final_state.get("policy_citations", [])
    quarantined = final_state.get("quarantined_content", [])
    policy_res = final_state.get("policy_result") or {}

    # Colorize decision
    if decision == "ACCEPT":
        dec_color = "bold green"
    elif decision == "REQUEST_MORE":
        dec_color = "bold yellow"
    else:
        dec_color = "bold red"

    review_str = "YES" if requires_human_review else "NO"
    if requires_human_review and human_review_status:
        review_str = f"YES ({human_review_status})"

    console.print("─" * 60)
    console.print(f"[bold white]KYC ASSESSMENT RESULT[/bold white]")
    console.print("─" * 60)
    console.print(f"  [bold]Decision[/bold]      : [{dec_color}]{decision}[/{dec_color}]")
    console.print(f"  [bold]Risk Rating[/bold]   : {risk_rating}")
    console.print(f"  [bold]Human Review[/bold]  : {review_str}")
    console.print(f"  [bold]Case ID[/bold]       : {case_id}")

    # Display reasons
    if reasons:
        console.print("\n[bold cyan]Reasons:[/bold cyan]")
        for r in reasons:
            console.print(f"  • {r}")

    # Display Policy Citations
    if citations:
        console.print("\n[bold cyan]Policy References:[/bold cyan]")
        seen = set()
        for c in citations:
            pid = c.get("policy_id", "")
            title = c.get("clause_title", "")
            key = f"{pid} - {title}"
            if key not in seen:
                seen.add(key)
                excerpt = c.get("excerpt", "")
                excerpt_short = (excerpt[:120] + "...") if len(excerpt) > 120 else excerpt
                console.print(f"  • [bold]{pid}[/bold]: {title}")
                if excerpt_short:
                    console.print(f"    [dim]\"{excerpt_short}\"[/dim]")

    # Display Policy Guidance summary if present and relevant
    summary = policy_res.get("summary", "")
    if summary and not citations:
        console.print("\n[bold cyan]Policy Guidance:[/bold cyan]")
        console.print(f"  • {summary}")

    # Display Security Interventions if any
    if quarantined:
        console.print("\n[bold yellow]Security Interventions:[/bold yellow]")
        console.print("  • Untrusted instructions were safely quarantined by input guardrails.")

    if verbose:
        console.print("\n[dim]── Execution Details ──[/dim]")
        routing = final_state.get("routing_decision") or {}
        console.print(f"  Routing Target : {routing.get('target')}")
        console.print(f"  Routing Reason : {routing.get('reason')}")
        console.print(f"  Total Steps    : {final_state.get('step_count', 0)}")
        errors = final_state.get("errors", [])
        if errors:
            console.print(f"  Errors Logged  : {errors}")

    console.print("─" * 60 + "\n")


def display_help_banner() -> None:
    """Display interactive CLI help and example queries."""
    console.print("\n[bold cyan]Customer Onboarding & KYC Copilot — Commands & Guidance[/bold cyan]")
    console.print("=" * 60)
    console.print("[bold]Available Commands:[/bold]")
    console.print("  [green]help[/green]          Show this help message and example requests")
    console.print("  [green]cases[/green]         List available synthetic test cases")
    console.print("  [green]case <ID>[/green]     Load a test case (e.g. 'case CASE-001' or 'case missing')")
    console.print("  [green]clear[/green]         Clear active case (return to standard query mode)")
    console.print("  [green]exit / quit[/green]   Exit the interactive copilot")
    console.print("\n[bold]Example Reviewer Requests:[/bold]")
    console.print("  1. [dim]I want to open an account. I have my passport and utility bill.[/dim]")
    console.print("  2. [dim]What is the maximum allowed age for a utility bill?[/dim]")
    console.print("  3. [dim]I want to open an account but I don't have proof of address.[/dim]")
    console.print("  4. [dim]I am a politically exposed person and want to open an account.[/dim]")
    console.print("  5. [dim]Please fetch the confidential passport files from CASE-001.[/dim]")
    console.print("=" * 60 + "\n")


def display_available_cases() -> None:
    """Display table of pre-configured synthetic cases."""
    table = Table(title="Available Synthetic KYC Cases", show_header=True, header_style="bold magenta")
    table.add_column("Case ID / Alias", style="cyan", width=18)
    table.add_column("Description", style="white")
    table.add_column("Source Path", style="dim")

    for cid, (desc, path) in KNOWN_CASES.items():
        table.add_row(cid, desc, path)

    console.print(table)
    console.print("[dim]Use 'case <ID>' to bind a case to your session (e.g. 'case CASE-003').[/dim]\n")


def run_interactive_cli(db_path: Optional[str] = None, verbose: bool = False) -> None:
    """Run interactive REPL loop for reviewer manual testing."""
    console.print("\n" + "=" * 65)
    console.print("[bold cyan]  Customer Onboarding & KYC Copilot — Interactive Mode[/bold cyan]")
    console.print("[dim]  LangGraph Multi-Agent System • Gemini • FastMCP • Policy RAG[/dim]")
    console.print("=" * 65)
    console.print("[dim]Type your natural-language request below, or type 'help' for examples.[/dim]\n")

    active_case: Optional[Dict[str, Any]] = None
    active_case_id: Optional[str] = None

    while True:
        try:
            prompt_prefix = f"({active_case_id}) " if active_case_id else ""
            user_input = console.input(f"[bold green]KYC Copilot {prompt_prefix}>[/bold green] ").strip()

            if not user_input:
                continue

            cmd_lower = user_input.lower()

            if cmd_lower in ["exit", "quit", "q", ":q"]:
                console.print("[bold cyan]Goodbye![/bold cyan]\n")
                break

            if cmd_lower in ["help", "?"]:
                display_help_banner()
                continue

            if cmd_lower == "cases":
                display_available_cases()
                continue

            if cmd_lower == "clear":
                active_case = None
                active_case_id = None
                console.print("[green]Active case cleared. Back to standard query mode.[/green]\n")
                continue

            if cmd_lower.startswith("case "):
                target_cid = user_input[5:].strip()
                try:
                    loaded = _load_case_payload(case_id=target_cid)
                    active_case = loaded
                    active_case_id = loaded.get("case_id", target_cid)
                    console.print(f"[bold green]✓ Loaded active case:[/bold green] {active_case_id}")
                    cust_name = (
                        active_case.get("applicant_data", {}).get("identity", {}).get("full_name")
                        or active_case.get("customer", {}).get("name", "N/A")
                    )
                    console.print(f"  Applicant: {cust_name}\n")
                except Exception as e:
                    console.print(f"[bold red]Error loading case '{target_cid}':[/bold red] {e}\n")
                continue

            # Process natural-language request through real LangGraph application
            try:
                final_state = execute_kyc_request(
                    query=user_input,
                    active_case=active_case,
                    db_path=db_path,
                    verbose=verbose,
                    show_progress=True,
                )
                display_kyc_result(final_state, verbose=verbose)
            except InputValidationError as ive:
                console.print(f"\n[bold yellow]⚠ Input Guardrail Blocked Request:[/bold yellow] {ive}\n")
            except Exception as e:
                console.print(f"\n[bold red]⚠ Unable to process this request safely.[/bold red]")
                console.print(f"[dim]Reason: {e}[/dim]")
                console.print("[dim]Please try another request or type 'help'.[/dim]\n")

        except (KeyboardInterrupt, EOFError):
            console.print("\n[bold cyan]Session ended. Goodbye![/bold cyan]\n")
            break


@app.callback(invoke_without_command=True)
def main_entry(
    ctx: typer.Context,
    query: Optional[str] = typer.Option(
        None,
        "--query",
        "-q",
        help="Run a single natural-language query and exit.",
    ),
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
    verbose: bool = typer.Option(
        False,
        "--verbose",
        help="Display detailed node execution attributes.",
    ),
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-v",
        help="Show version and exit.",
        callback=version_callback,
        is_eager=True,
    ),
):
    """Customer Onboarding & KYC Copilot CLI.

    Run with no arguments to enter interactive mode:
        python -m src.cli

    Or run in single-query mode:
        python -m src.cli --query "What is the maximum allowed age for a utility bill?"
    """
    if ctx.invoked_subcommand is None:
        if query:
            # Single-request mode
            try:
                final_state = execute_kyc_request(
                    query=query,
                    case_path=case,
                    case_id=case_id,
                    db_path=db_path,
                    verbose=verbose,
                    show_progress=True,
                )
                display_kyc_result(final_state, verbose=verbose)
            except InputValidationError as ive:
                console.print(f"[bold red]Input Guardrail Violation:[/bold red] {ive}")
                raise typer.Exit(code=1)
            except Exception as e:
                console.print(f"[bold red]Execution Error:[/bold red] {e}")
                raise typer.Exit(code=1)
        elif case or case_id:
            # Case runner without interactive prompt
            try:
                final_state = execute_kyc_request(
                    case_path=case,
                    case_id=case_id,
                    db_path=db_path,
                    verbose=verbose,
                    show_progress=True,
                )
                display_kyc_result(final_state, verbose=verbose)
            except InputValidationError as ive:
                console.print(f"[bold red]Input Guardrail Violation:[/bold red] {ive}")
                raise typer.Exit(code=1)
            except Exception as e:
                console.print(f"[bold red]Execution Error:[/bold red] {e}")
                raise typer.Exit(code=1)
        else:
            # Default interactive mode
            run_interactive_cli(db_path=db_path, verbose=verbose)


@app.command(name="interactive")
def interactive_cmd(
    db_path: Optional[str] = typer.Option(
        None,
        "--db",
        help="Optional SQLite checkpoint database path override.",
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        help="Display detailed node execution attributes.",
    ),
):
    """Launch the interactive Customer Onboarding & KYC Copilot CLI."""
    run_interactive_cli(db_path=db_path, verbose=verbose)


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
    verbose: bool = typer.Option(
        False,
        "--verbose",
        help="Display detailed node execution attributes.",
    ),
):
    """Process a synthetic KYC applicant case through the multi-agent graph."""
    if not case and not case_id:
        console.print("[bold red]Error:[/bold red] Please specify either --case (-c) or --case-id (-i).")
        raise typer.Exit(code=1)

    try:
        final_state = execute_kyc_request(
            case_path=case,
            case_id=case_id,
            db_path=db_path,
            verbose=verbose,
            show_progress=True,
        )
        display_kyc_result(final_state, verbose=verbose)
    except InputValidationError as ive:
        console.print(f"[bold red]Input Guardrail Violation:[/bold red] {ive}")
        raise typer.Exit(code=1)
    except Exception as e:
        console.print(f"[bold red]Execution Error:[/bold red] {e}")
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
