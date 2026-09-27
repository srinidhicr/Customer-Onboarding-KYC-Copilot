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

from src.guardrails.pii import sanitize_for_log

# Backward compatibility alias for tests
_sanitize_dict = sanitize_for_log


def _ensure_logs_dir() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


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
        "args": sanitize_for_log(args),
        "result": sanitize_for_log(result) if result is not None else None,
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
        "payload": sanitize_for_log(payload),
    }

    with open(MCP_TRANSCRIPT_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")

    return entry
