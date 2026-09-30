"""Generate reports/dashboard.png and reports/dashboard_data.csv.

Both artifacts are rendered from reports/golden_signals.json, which is itself
derived from real spans, tool logs and evaluation results. The CSV is the
underlying evidence; the PNG is the visual summary.

Usage:
    python scripts/generate_dashboard.py
"""

import argparse
import json
import os
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from rich.console import Console

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ["PHOENIX_WORKING_DIR"] = str(PROJECT_ROOT / "data" / "phoenix")

from src.config import settings
from src.observability.metrics import build_dashboard_frame

console = Console()

BAR_COLOR = "#4C72B0"
ACCENT_COLOR = "#DD8452"
QUALITY_COLOR = "#55A868"


def _bar(ax, labels, values, title, xlabel, color):
    """Horizontal bar panel with value labels; renders a placeholder when empty."""
    ax.set_title(title, fontsize=10, loc="left")
    if not labels:
        ax.text(0.5, 0.5, "no evidence", ha="center", va="center", fontsize=9, color="grey")
        ax.set_axis_off()
        return

    positions = range(len(labels))
    ax.barh(list(positions), values, color=color, height=0.6)
    ax.set_yticks(list(positions))
    ax.set_yticklabels(labels, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel(xlabel, fontsize=8)
    ax.tick_params(axis="x", labelsize=8)
    ax.grid(axis="x", linestyle=":", alpha=0.4)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)

    span = max(values) if values else 0
    for pos, value in zip(positions, values):
        ax.text(
            value + span * 0.02,
            pos,
            f"{value:,.2f}" if span < 100 else f"{value:,.0f}",
            va="center",
            fontsize=7,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Render the KYC Copilot evidence dashboard.")
    parser.add_argument(
        "--signals",
        type=str,
        default=str(settings.REPORTS_DIR / "golden_signals.json"),
        help="Path to golden_signals.json.",
    )
    parser.add_argument(
        "--png",
        type=str,
        default=str(settings.REPORTS_DIR / "dashboard.png"),
        help="Destination path for the dashboard PNG.",
    )
    parser.add_argument(
        "--csv",
        type=str,
        default=str(settings.REPORTS_DIR / "dashboard_data.csv"),
        help="Destination path for the dashboard CSV.",
    )
    args = parser.parse_args()

    signals_path = Path(args.signals)
    if not signals_path.exists():
        console.print(
            f"[bold red]Missing {signals_path}.[/bold red] Run scripts/generate_metrics.py first."
        )
        return 1

    with open(signals_path, "r", encoding="utf-8") as f:
        signals = json.load(f)

    frame = build_dashboard_frame(signals)
    csv_path = Path(args.csv)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(csv_path, index=False)

    def rows(group):
        subset = frame[frame["group"] == group]
        return subset["metric"].tolist(), subset["value"].tolist()

    fig, axes = plt.subplots(2, 3, figsize=(16, 9))
    fig.suptitle(
        "Customer Onboarding & KYC Copilot — Golden Signals\n"
        f"model={signals['metadata']['model']}  "
        f"spans={signals['metadata']['spans_analyzed']}  "
        f"tool_calls={signals['metadata']['tool_calls_analyzed']}  "
        f"generated={signals['metadata']['generated_at']}",
        fontsize=11,
    )

    labels, values = rows("end_to_end_latency")
    _bar(axes[0][0], labels, values, "End-to-end run latency", "milliseconds", BAR_COLOR)

    labels, values = rows("latency_by_agent")
    _bar(axes[0][1], labels, values, "Latency by agent (p50)", "milliseconds", BAR_COLOR)

    labels, values = rows("tool_latency")
    _bar(axes[0][2], labels, values, "Tool latency (p50)", "milliseconds", ACCENT_COLOR)

    labels, values = rows("token_usage")
    _bar(axes[1][0], labels, values, "Token usage", "tokens", ACCENT_COLOR)

    labels, values = rows("evaluation")
    _bar(axes[1][1], labels, values, "Evaluation quality", "ratio / score", QUALITY_COLOR)

    ax = axes[1][2]
    ax.set_axis_off()
    ax.set_title("Cost & coverage", fontsize=10, loc="left")
    tokens = signals.get("tokens_and_cost", {})
    quality = signals.get("quality", {})
    coverage = quality.get("llm_judge_coverage", {}) or {}
    summary_lines = [
        f"estimated cost: ${tokens.get('estimated_cost_usd', 0):.6f}",
        f"input price: ${tokens.get('pricing_usd_per_mtok', {}).get('input', 0)}/Mtok",
        f"output price: ${tokens.get('pricing_usd_per_mtok', {}).get('output', 0)}/Mtok",
        f"instrumented LLM calls: {tokens.get('instrumented_llm_calls', 0)}",
        "",
        f"golden cases: {quality.get('total_cases', 0)}",
        f"passed: {quality.get('passed_cases', 0)}",
        f"judge coverage: {coverage.get('successful', 0)}/{coverage.get('total_cases', 0)}",
        f"quota blocked: {coverage.get('quota_blocked', 0)}",
        f"hallucination rate: {quality.get('hallucination_rate')}",
    ]
    ax.text(0.0, 0.95, "\n".join(summary_lines), va="top", fontsize=9, family="monospace")

    fig.tight_layout(rect=(0, 0, 1, 0.93))
    png_path = Path(args.png)
    png_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(png_path, dpi=120)
    plt.close(fig)

    console.print(f"[bold green]Written:[/bold green] {csv_path} ({len(frame)} rows)")
    console.print(f"[bold green]Written:[/bold green] {png_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
