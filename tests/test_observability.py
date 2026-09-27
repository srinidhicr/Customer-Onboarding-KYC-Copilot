"""Observability, OpenTelemetry Tracing, and Phoenix Parquet Export Tests (M5).

Classification: Fast Suite (not integration)
Tests local in-process tracer setup, span generation, attributes sanitization, and Parquet export.
"""

import json
import pytest
from pathlib import Path
import pandas as pd
import pyarrow.parquet as pq

from src.observability.tracing import (
    init_tracing,
    get_tracer,
    start_custom_span,
    get_captured_spans,
    clear_captured_spans,
    export_trace_spans_to_parquet,
)
from src.tools.mcp_client import mcp_verify_document
from src.tools.rag_tool import retrieve_policy_chunks


# ─────────────────────────────────────────────────────────────────────────────
# 1. Tracer Provider & Initialization Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_tracing_initialization():
    """Verify that OpenTelemetry TracerProvider and in-memory exporter initialize cleanly."""
    provider, exporter = init_tracing(force_reinit=True)
    assert provider is not None
    assert exporter is not None

    tracer = get_tracer("test-tracer")
    assert tracer is not None


def test_custom_span_creation_and_context():
    """Verify that start_custom_span creates valid OpenTelemetry spans with hex IDs."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    tracer = get_tracer("test-copilot")
    with tracer.start_as_current_span("parent_test_span") as parent:
        with start_custom_span("child_test_span", attributes={"test_key": "test_val", "dob": "1990-01-01"}):
            pass

    spans = get_captured_spans()
    assert len(spans) >= 2

    child_span = next(s for s in spans if s.name == "child_test_span")
    parent_span = next(s for s in spans if s.name == "parent_test_span")

    # Verify ID formatting
    child_trace_id = f"{child_span.get_span_context().trace_id:032x}"
    child_span_id = f"{child_span.get_span_context().span_id:016x}"
    parent_span_id = f"{parent_span.get_span_context().span_id:016x}"

    assert len(child_trace_id) == 32
    assert len(child_span_id) == 16
    assert f"{child_span.parent.span_id:016x}" == parent_span_id

    # Verify PII was redacted in custom span attributes
    assert child_span.attributes.get("dob") == "REDACTED_DOB"
    assert "1990-01-01" not in str(child_span.attributes)


# ─────────────────────────────────────────────────────────────────────────────
# 2. Tool Span Instrumentation Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_tool_span_instrumentation():
    """Verify that MCP tool invocations generate traced spans."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    doc = {
        "type": "PASSPORT",
        "is_expired": False,
        "expiry_date": "2030-01-01",
        "passport_number": "P12345678",
    }
    mcp_verify_document("PASSPORT", doc)

    spans = get_captured_spans()
    mcp_spans = [s for s in spans if "mcp.verify_document" in s.name]
    assert len(mcp_spans) >= 1

    span = mcp_spans[0]
    assert span.name == "mcp.verify_document"
    # Document number should be redacted in span attributes
    assert "P12345678" not in str(span.attributes)


def test_rag_tool_span_instrumentation():
    """Verify that Chroma RAG policy retrieval generates traced spans."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    retrieve_policy_chunks(query="passport requirements", top_k=2)

    spans = get_captured_spans()
    rag_spans = [s for s in spans if "rag.retrieve_policy_chunks" in s.name]
    assert len(rag_spans) >= 1

    span = rag_spans[0]
    assert span.name == "rag.retrieve_policy_chunks"
    assert span.attributes.get("rag.query") == "passport requirements"


# ─────────────────────────────────────────────────────────────────────────────
# 3. Parquet Export & Schema Validation
# ─────────────────────────────────────────────────────────────────────────────

def test_parquet_export_schema_and_integrity(tmp_path):
    """Verify that export_trace_spans_to_parquet generates valid Parquet with all required columns."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    # Generate sample spans
    with start_custom_span("test_span_1", attributes={"applicant_id": "APPL-123", "ssn": "123-45-6789"}):
        pass

    target_file = tmp_path / "test_spans.parquet"
    df = export_trace_spans_to_parquet(str(target_file))

    assert target_file.exists()
    assert len(df) >= 1

    # Verify column presence
    expected_cols = {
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
    }
    assert expected_cols.issubset(set(df.columns))

    # Read back through PyArrow
    table = pq.read_table(target_file)
    assert table.num_rows == len(df)

    # Verify PII sanitization in Parquet dataframe
    raw_text = str(df["attributes"].values)
    assert "123-45-6789" not in raw_text
    assert "REDACTED" in raw_text


# ─────────────────────────────────────────────────────────────────────────────
# 4. MCP Context Correlation & OpenInference Telemetry Sanitization Tests
# ─────────────────────────────────────────────────────────────────────────────

def test_mcp_span_trace_correlation():
    """Verify that MCP tool spans inherit active trace ID and parent span ID without orphan root traces."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    tracer = get_tracer("test-copilot")
    with start_custom_span("parent_application_flow", attributes={"case_id": "CASE-SYNTH-001"}) as parent:
        parent_ctx = parent.get_span_context()
        expected_trace_id = f"{parent_ctx.trace_id:032x}"
        expected_parent_id = f"{parent_ctx.span_id:016x}"

        doc = {
            "type": "PASSPORT",
            "is_expired": False,
            "expiry_date": "2030-01-01",
            "passport_number": "P12345678",
        }
        mcp_verify_document("PASSPORT", doc)

    spans = get_captured_spans()
    mcp_spans = [s for s in spans if s.name == "mcp.verify_document"]
    assert len(mcp_spans) >= 1

    mcp_span = mcp_spans[0]
    mcp_trace_id = f"{mcp_span.get_span_context().trace_id:032x}"
    mcp_parent_id = f"{mcp_span.parent.span_id:016x}" if mcp_span.parent else None

    # Assert exact trace_id match and proper parent correlation
    assert mcp_trace_id == expected_trace_id
    assert mcp_parent_id == expected_parent_id
    assert mcp_parent_id is not None


def test_openinference_telemetry_pii_sanitization(tmp_path):
    """Verify that OpenInference nested JSON attributes (input.value, output.value) are strictly sanitized of PII."""
    init_tracing(force_reinit=True)
    clear_captured_spans()

    # Create span simulating OpenInference graph and node attributes
    nested_state = {
        "case_id": "CASE-SYNTH-001",
        "applicant_data": {
            "identity": {
                "full_name": "Jane Doe",
                "dob": "1990-01-01",
                "ssn": "123-45-6789",
            },
            "documents": [
                {"type": "PASSPORT", "document_number": "SYNTH-GBR-987211"},
                {"type": "UTILITY_BILL", "document_number": "SYNTH-UTIL-44219"},
            ],
        },
        "raw_applicant_text": "Born 1990-01-01, passport P98765432, ssn 123-45-6789",
    }

    with start_custom_span(
        "mock_langgraph_node",
        attributes={
            "input.value": json.dumps(nested_state),
            "output.value": json.dumps(nested_state),
            "llm.input_messages.0.message.content": "Evaluate applicant with passport SYNTH-GBR-987211 born 1990-01-01",
        },
    ):
        pass

    target_file = tmp_path / "telemetry_sanitization_test.parquet"
    df = export_trace_spans_to_parquet(str(target_file))

    raw_attr_text = str(df["attributes"].values)

    # 1. Assert zero plaintext sensitive values
    assert "SYNTH-GBR-987211" not in raw_attr_text
    assert "SYNTH-UTIL-44219" not in raw_attr_text
    assert "1990-01-01" not in raw_attr_text
    assert "123-45-6789" not in raw_attr_text
    assert "P98765432" not in raw_attr_text

    # 2. Assert redaction markers are present
    assert "REDACTED" in raw_attr_text

    # 3. Assert safe metadata is preserved
    assert "CASE-SYNTH-001" in raw_attr_text
    assert "mock_langgraph_node" in str(df["name"].values)

