"""Generate reports/golden_signals.json from committed runtime evidence.

Reads the exported Phoenix/OpenTelemetry spans, the MCP/RAG tool call log and the
DeepEval evaluation report, then writes the golden signals record required by
ARCHITECTURE.md section 34. No value is synthesized: run scripts/generate_traces.py
and scripts/run_evaluation.py first so the evidence exists.

Usage:
    python scripts/generate_metrics.py
"""

import argparse
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["PHOENIX_WORKING_DIR"] = str(PROJECT_ROOT / "data" / "phoenix")

from src.config import settings
from src.observability.metrics import write_golden_signals

console = Console()


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate KYC Copilot golden signals.")
    parser.add_argument(
        "--traces",
        type=str,
        default=str(settings.TRACES_DIR / "phoenix_spans.parquet"),
        help="Path to the exported span Parquet file.",
    )
    parser.add_argument(
        "--tool-log",
        type=str,
        default=str(settings.LOGS_DIR / "tool_calls.jsonl"),
        help="Path to the tool invocation log.",
    )
    parser.add_argument(
        "--eval-report",
        type=str,
        default=str(settings.REPORTS_DIR / "eval_report.json"),
        help="Path to the machine-generated evaluation report.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(settings.REPORTS_DIR / "golden_signals.json"),
        help="Destination path for golden_signals.json.",
    )
    args = parser.parse_args()

    try:
        signals = write_golden_signals(
            output_path=Path(args.output),
            parquet_path=Path(args.traces),
            tool_log_path=Path(args.tool_log),
            eval_report_path=Path(args.eval_report),
        )
    except FileNotFoundError as exc:
        console.print(f"[bold red]Missing evidence:[/bold red] {exc}")
        return 1

    meta = signals["metadata"]
    console.print("[bold blue]=== KYC Copilot Golden Signals ===[/bold blue]")
    console.print(
        f"Spans analyzed: [green]{meta['spans_analyzed']}[/green]  "
        f"Tool calls analyzed: [green]{meta['tool_calls_analyzed']}[/green]  "
        f"Model: [cyan]{meta['model']}[/cyan]\n"
    )

    table = Table(title="Golden Signals", header_style="bold magenta")
    table.add_column("Signal", style="cyan")
    table.add_column("Value", justify="right")

    for key, value in signals["signals"].items():
        table.add_row(key, "n/a" if value is None else str(value))

    console.print(table)
    console.print(f"\n[bold green]Written:[/bold green] {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
