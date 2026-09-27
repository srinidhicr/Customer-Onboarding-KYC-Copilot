"""CLI entry point for Customer Onboarding & KYC Copilot."""

import sys
from pathlib import Path
from typing import Optional
import typer
from rich.console import Console

from src import __version__
from src.config import settings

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


@app.command(name="run")
def run_case(
    case: Path = typer.Option(
        ...,
        "--case",
        "-c",
        help="Path to synthetic applicant case JSON file.",
        exists=True,
        file_okay=True,
        dir_okay=False,
        readable=True,
    ),
):
    """Process a synthetic KYC applicant case (Execution enabled in Milestone M1)."""
    console.print(f"[bold blue]Processing synthetic case:[/bold blue] {case}")
    console.print("[yellow]Core agentic graph execution will be enabled in Milestone M1.[/yellow]")


if __name__ == "__main__":
    app()
