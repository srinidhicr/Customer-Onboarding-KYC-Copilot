"""Application-level normalized tool logging and MCP transcript logging.

Writes sanitized telemetry to:
  - logs/tool_calls.jsonl      (Application-level normalized telemetry)
  - logs/mcp_transcript.jsonl  (MCP request/response transcript)

Security invariant:
  Never log unmasked DOBs, raw identity document numbers, or unquarantined PII.
"""

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

LOGS_DIR = Path(__file__).resolve().parent.parent.parent / "logs"
TOOL_LOGS_FILE = LOGS_DIR / "tool_calls.jsonl"
MCP_TRANSCRIPT_FILE = LOGS_DIR / "mcp_transcript.jsonl"

# Centralized sensitive key definitions for PII redaction
DOB_KEYS = {"dob", "date_of_birth", "birth_date", "year_of_birth"}
ID_DOC_KEYS = {
    "document_id",
    "document_number",
    "passport_number",
    "national_id_number",
    "ssn",
    "tax_id",
    "id_number",
    "licence_number",
    "license_number",
}


def _ensure_logs_dir() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def _sanitize_dict(obj: Any) -> Any:
    """Recursively redact sensitive identity keys (DOB, unmasked document numbers/IDs)."""
    if isinstance(obj, dict):
        sanitized = {}
        for k, v in obj.items():
            k_lower = k.lower()
            if k_lower in DOB_KEYS:
                # If already masked (contains '*'), preserve masked form; else redact
                if isinstance(v, str) and "*" in v:
                    sanitized[k] = v
                else:
                    sanitized[k] = "REDACTED_DOB"
            elif k_lower in ID_DOC_KEYS:
                # If already masked (contains '*'), preserve masked form; else redact
                if isinstance(v, str) and "*" in v:
                    sanitized[k] = v
                else:
                    sanitized[k] = "REDACTED_ID"
            else:
                sanitized[k] = _sanitize_dict(v)
        return sanitized
    elif isinstance(obj, list):
        return [_sanitize_dict(item) for item in obj]
    return obj


def log_tool_call(
    agent: str,
    node: str,
    tool_name: str,
    args: Dict[str, Any],
    result: Any,
    latency_ms: float,
    status: str = "success",
    error_msg: Optional[str] = None,
) -> Dict[str, Any]:
    """Log an application-level tool call to logs/tool_calls.jsonl."""
    _ensure_logs_dir()
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "agent": agent,
        "node": node,
        "tool_name": tool_name,
        "args": _sanitize_dict(args),
        "result": _sanitize_dict(result) if result is not None else None,
        "latency_ms": round(latency_ms, 2),
        "status": status,
    }
    if error_msg:
        entry["error"] = error_msg

    with open(TOOL_LOGS_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    return entry


def log_mcp_event(
    direction: str,
    tool_name: str,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    """Log an MCP client/server event to logs/mcp_transcript.jsonl."""
    _ensure_logs_dir()
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "direction": direction,  # "client_to_server" or "server_to_client"
        "tool": tool_name,
        "payload": _sanitize_dict(payload),
    }

    with open(MCP_TRANSCRIPT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    return entry
