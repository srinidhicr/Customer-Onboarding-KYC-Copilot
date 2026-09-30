"""OpenTelemetry and Arize Phoenix Tracing Module for KYC Copilot.

Provides:
  1. Local in-process OpenTelemetry TracerProvider with OpenInference LangChain instrumentation.
  2. PII-sanitized custom span helpers for MCP tools, Chroma RAG, and guardrail validations.
  3. Structured Parquet exporter generating traces/phoenix_spans.parquet from real runtime spans.
  4. Clean lifecycle management (setup, flush, export, shutdown) without external Docker/DB dependencies.
"""

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import pandas as pd
    import pyarrow as pa
    import pyarrow.parquet as pq
    _HAS_PARQUET = True
except (ImportError, Exception):
    pd = None
    pa = None
    pq = None
    _HAS_PARQUET = False

from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider, ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode, SpanKind
try:
    from openinference.instrumentation.langchain import LangChainInstrumentor
    _HAS_OPENINFERENCE = True
except ImportError:
    LangChainInstrumentor = None
    _HAS_OPENINFERENCE = False

from src.config import settings
from src.guardrails.pii import sanitize_for_log

logger = logging.getLogger(__name__)

# Ensure Phoenix working dir stays inside project directory
os.environ["PHOENIX_WORKING_DIR"] = str(settings.DATA_DIR / "phoenix")

# Global singleton exporter and provider
_IN_MEMORY_EXPORTER: Optional[InMemorySpanExporter] = None
_TRACER_PROVIDER: Optional[TracerProvider] = None
_INSTRUMENTED: bool = False


def init_tracing(force_reinit: bool = False) -> Tuple[TracerProvider, InMemorySpanExporter]:
    """Initialize OpenTelemetry TracerProvider with OpenInference LangChain auto-instrumentation.

    Returns:
        Tuple of (TracerProvider, InMemorySpanExporter).
    """
    global _IN_MEMORY_EXPORTER, _TRACER_PROVIDER, _INSTRUMENTED

    if _TRACER_PROVIDER is not None:
        if force_reinit and _IN_MEMORY_EXPORTER is not None:
            _IN_MEMORY_EXPORTER.clear()
        return _TRACER_PROVIDER, _IN_MEMORY_EXPORTER  # type: ignore[return-value]

    # Create in-memory span exporter for local execution and Parquet export
    _IN_MEMORY_EXPORTER = InMemorySpanExporter()
    span_processor = SimpleSpanProcessor(_IN_MEMORY_EXPORTER)

    # Configure TracerProvider
    _TRACER_PROVIDER = TracerProvider()
    _TRACER_PROVIDER.add_span_processor(span_processor)

    # Set as global OpenTelemetry tracer provider
    try:
        trace.set_tracer_provider(_TRACER_PROVIDER)
    except Exception as e:
        logger.debug(f"TracerProvider already registered globally: {e}")

    # Auto-instrument LangChain & LangGraph with OpenInference
    if not _INSTRUMENTED:
        if _HAS_OPENINFERENCE and LangChainInstrumentor is not None:
            try:
                LangChainInstrumentor().instrument(tracer_provider=_TRACER_PROVIDER)
                _INSTRUMENTED = True
                logger.info("OpenInference LangChain auto-instrumentation enabled.")
            except Exception as e:
                logger.warning(f"OpenInference auto-instrumentation warning: {e}")

    settings.TRACES_DIR.mkdir(parents=True, exist_ok=True)
    return _TRACER_PROVIDER, _IN_MEMORY_EXPORTER


def get_tracer(name: str = "kyc-copilot") -> trace.Tracer:
    """Get a named OpenTelemetry tracer instance."""
    if _TRACER_PROVIDER is None:
        init_tracing()
    if _TRACER_PROVIDER is not None:
        return _TRACER_PROVIDER.get_tracer(name)
    return trace.get_tracer(name)


def start_custom_span(
    name: str,
    attributes: Optional[Dict[str, Any]] = None,
    kind: SpanKind = SpanKind.INTERNAL,
    context: Optional[Any] = None,
):
    """Start an OpenTelemetry span with strict PII sanitization and active context propagation."""
    tracer = get_tracer()
    sanitized_attrs = {}
    if attributes:
        sanitized_dict = sanitize_for_log(attributes)
        for k, v in sanitized_dict.items():
            if isinstance(v, (str, bool, int, float)):
                sanitized_attrs[k] = v
            else:
                sanitized_attrs[k] = json.dumps(v)

    return tracer.start_as_current_span(
        name=name,
        context=context,
        attributes=sanitized_attrs,
        kind=kind,
    )


def get_captured_spans() -> List[ReadableSpan]:
    """Retrieve all finished spans currently captured in memory."""
    if _IN_MEMORY_EXPORTER is None:
        return []
    return _IN_MEMORY_EXPORTER.get_finished_spans()


def clear_captured_spans() -> None:
    """Clear in-memory span buffer."""
    if _IN_MEMORY_EXPORTER is not None:
        _IN_MEMORY_EXPORTER.clear()


def export_trace_spans_to_parquet(
    target_path: Optional[str] = None,
    clear_after: bool = False,
) -> pd.DataFrame:
    """Export all captured OpenTelemetry / Phoenix spans to a structured Parquet file.

    Guarantees:
      - Valid trace_id (hex), span_id (hex), and parent_id (hex) columns.
      - Start time, end time, duration_ms, status_code, and sanitized attributes.
      - Machine-readable DataFrame written to disk via pyarrow.

    Args:
        target_path: Destination path for Parquet file (defaults to settings.TRACES_DIR / 'phoenix_spans.parquet').
        clear_after: Whether to clear the in-memory exporter after export.

    Returns:
        pandas DataFrame containing exported trace spans.
    """
    destination = Path(target_path) if target_path else settings.TRACES_DIR / "phoenix_spans.parquet"
    destination.parent.mkdir(parents=True, exist_ok=True)

    spans = get_captured_spans()
    records = []

    for span in spans:
        ctx = span.get_span_context()
        trace_id_hex = f"{ctx.trace_id:032x}" if ctx and ctx.trace_id else "0" * 32
        span_id_hex = f"{ctx.span_id:016x}" if ctx and ctx.span_id else "0" * 16
        parent_id_hex = f"{span.parent.span_id:016x}" if span.parent and span.parent.span_id else None

        start_dt = datetime.fromtimestamp(span.start_time / 1e9, tz=timezone.utc) if span.start_time else None
        end_dt = datetime.fromtimestamp(span.end_time / 1e9, tz=timezone.utc) if span.end_time else None
        duration_ms = (span.end_time - span.start_time) / 1e6 if (span.end_time and span.start_time) else 0.0

        # Sanitize attributes dictionary
        raw_attributes = dict(span.attributes or {})
        sanitized_attributes = sanitize_for_log(raw_attributes)

        status_code_str = span.status.status_code.name if span.status else "UNSET"
        status_desc = span.status.description if span.status else ""

        records.append({
            "trace_id": trace_id_hex,
            "span_id": span_id_hex,
            "parent_id": parent_id_hex,
            "name": span.name,
            "span_kind": span.kind.name if hasattr(span, "kind") and hasattr(span.kind, "name") else "INTERNAL",
            "start_time": start_dt.isoformat() if start_dt else None,
            "end_time": end_dt.isoformat() if end_dt else None,
            "duration_ms": round(duration_ms, 2),
            "status_code": status_code_str,
            "status_message": status_desc,
            "attributes": json.dumps(sanitized_attributes),
            "events_count": len(span.events) if span.events else 0,
        })

    if not _HAS_PARQUET:
        logger.warning("pandas / pyarrow not installed; skipping parquet export.")
        if clear_after:
            clear_captured_spans()
        return records

    df = pd.DataFrame(records)

    # If empty, construct empty dataframe with proper columns
    if df.empty:
        df = pd.DataFrame(columns=[
            "trace_id",
            "span_id",
            "parent_id",
            "name",
            "span_kind",
            "start_time",
            "end_time",
            "duration_ms",
            "status_code",
            "status_message",
            "attributes",
            "events_count",
        ])

    table = pa.Table.from_pandas(df)
    pq.write_table(table, destination)
    logger.info(f"Exported {len(df)} Phoenix spans to {destination}")

    if clear_after:
        clear_captured_spans()

    return df
