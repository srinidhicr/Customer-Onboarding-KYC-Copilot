"""Application-level normalized tool logging and MCP transcript logging.

Writes sanitized telemetry to:
  - logs/tool_calls.jsonl      (Application-level normalized telemetry)
  - logs/mcp_transcript.jsonl  (MCP request/response transcript)

Security invariant:
  Never log unmasked DOBs, raw identity document numbers, or unquarantined PII.
"""

import json
import threading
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


# Document and risk verification run concurrently in the LangGraph fan-out, so
# both worker threads append to these logs. Without serialization a line can be
# interleaved mid-write and the JSONL evidence file stops parsing.
_WRITE_LOCK = threading.Lock()


def append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    """Append one JSON record as a single atomic line."""
    line = json.dumps(record) + chr(10)
    with _WRITE_LOCK:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()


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

    append_jsonl(TOOL_LOGS_FILE, entry)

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

    append_jsonl(MCP_TRANSCRIPT_FILE, entry)

    return entry
