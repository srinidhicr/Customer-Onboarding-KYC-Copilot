"""Consequential Action and Agent Decision Audit Logging Engine.

Records all major state transitions, agent decisions, guardrail enforcements,
and human review escalations to logs/agent_actions.jsonl with strict PII sanitization.
"""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

from src.config import settings
from src.guardrails.pii import sanitize_for_log
from src.tools.tool_logging import append_jsonl

AUDIT_LOG_FILE = settings.LOGS_DIR / "agent_actions.jsonl"


def log_agent_action(
    actor: str,
    action: str,
    case_id: Optional[str] = None,
    decision: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    status: str = "COMPLETED",
) -> Dict[str, Any]:
    """Record a consequential agent action to the audit log.

    Guarantees:
      - All details and arguments are sanitized through `sanitize_for_log`
        (DOB, passport/ID numbers, and SSNs are masked).
      - Structured JSONL entry is appended to logs/agent_actions.jsonl.

    Args:
        actor: Component or agent name (e.g. 'supervisor', 'document_agent', 'decision_aggregator', 'input_guardrail').
        action: Consequential action name (e.g. 'routing_decision', 'verify_documents', 'risk_screening', 'enforce_gate').
        case_id: Synthetic case identifier if available.
        decision: Outcome or verdict (e.g. 'ACCEPT', 'REFER', 'REQUEST_MORE', 'PASS', 'FAIL').
        details: Metadata, reasons, checks, or payload summary.
        status: Action status (default 'COMPLETED').

    Returns:
        The sanitized record dictionary as written to disk.
    """
    settings.LOGS_DIR.mkdir(parents=True, exist_ok=True)

    sanitized_details = sanitize_for_log(details) if details is not None else {}

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "action": action,
        "case_id": case_id or "UNKNOWN",
        "decision": decision,
        "status": status,
        "details": sanitized_details,
    }

    try:
        # Worker agents run concurrently in the graph fan-out, so the append is
        # serialized to keep each audit record on its own intact line.
        append_jsonl(AUDIT_LOG_FILE, record)
    except Exception as e:
        # Logging failure should not crash execution but should be captured
        print(f"[AUDIT LOGGING ERROR]: {e}")

    return record
