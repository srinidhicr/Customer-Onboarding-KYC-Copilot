"""Observability, telemetry, and audit package for KYC Copilot."""

from src.observability.audit import AUDIT_LOG_FILE, log_agent_action
from src.observability.tracing import (
    clear_captured_spans,
    export_trace_spans_to_parquet,
    get_captured_spans,
    get_tracer,
    init_tracing,
    start_custom_span,
)

__all__ = [
    "AUDIT_LOG_FILE",
    "log_agent_action",
    "init_tracing",
    "get_tracer",
    "start_custom_span",
    "export_trace_spans_to_parquet",
    "get_captured_spans",
    "clear_captured_spans",
]
