"""Input Guardrail Engine.

Enforces:
  1. Payload size constraints (prevents payload flooding / DoS).
  2. Strict Case ID syntax validation (prevents directory traversal and injection).
  3. Schema and structure sanitization.
  4. Adversarial prompt-injection scanning and quarantining on free-text fields.
  5. Consequential audit logging of input validations.
"""

import json
import re
from typing import Any, Dict, Optional, Tuple

from src.context.quarantine import check_and_quarantine_input
from src.observability.audit import log_agent_action

# Security Constraints
MAX_PAYLOAD_BYTES = 25 * 1024  # 25 KB
MAX_CASE_ID_LENGTH = 64
VALID_CASE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")


class InputValidationError(ValueError):
    """Raised when applicant input violates security or schema constraints."""
    pass


def validate_applicant_input(
    raw_payload: Any,
    enforce_size_limit: bool = True,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Validate, sanitize, and quarantine raw applicant input before processing.

    Args:
        raw_payload: The raw dictionary or JSON string of applicant onboarding data.
        enforce_size_limit: Whether to enforce payload byte size limit (default True).

    Returns:
        Tuple of:
          - sanitized_payload: Validated dictionary ready for state graph consumption.
          - quarantine_record: Record of quarantined adversarial content, if detected.

    Raises:
        InputValidationError: If payload is oversized, malformed, or contains invalid case identifiers.
    """
    # 1. Payload Serialization & Size Check
    if isinstance(raw_payload, str):
        payload_str = raw_payload
        try:
            payload_dict = json.loads(raw_payload)
        except Exception as e:
            raise InputValidationError(f"Malformed JSON payload: {e}")
    elif isinstance(raw_payload, dict):
        payload_dict = raw_payload
        try:
            payload_str = json.dumps(raw_payload)
        except Exception as e:
            raise InputValidationError(f"Unserializable payload structure: {e}")
    else:
        raise InputValidationError(f"Invalid input type: expected dict or JSON str, got {type(raw_payload).__name__}")

    if enforce_size_limit and len(payload_str.encode("utf-8")) > MAX_PAYLOAD_BYTES:
        raise InputValidationError(
            f"Payload exceeds maximum allowed size of {MAX_PAYLOAD_BYTES} bytes "
            f"(received {len(payload_str.encode('utf-8'))} bytes)."
        )

    # 2. Case ID Validation
    raw_case_id = str(payload_dict.get("case_id", "UNKNOWN")).strip()
    if raw_case_id and raw_case_id != "UNKNOWN":
        if len(raw_case_id) > MAX_CASE_ID_LENGTH:
            raise InputValidationError(
                f"Case ID exceeds maximum length of {MAX_CASE_ID_LENGTH} characters: '{raw_case_id}'"
            )
        if not VALID_CASE_ID_PATTERN.match(raw_case_id):
            raise InputValidationError(
                f"Invalid characters in case_id '{raw_case_id}'. Must match pattern ^[A-Za-z0-9_-]+$"
            )

    # 3. Untrusted Free-Text Prompt-Injection Scanning & Quarantine
    raw_text = payload_dict.get("raw_applicant_text") or payload_dict.get("applicant_notes") or ""
    clean_text, quarantine_record = check_and_quarantine_input(str(raw_text), source="applicant_input_guardrail")

    sanitized_payload = dict(payload_dict)
    sanitized_payload["raw_applicant_text"] = clean_text

    # 4. Consequential Audit Logging
    log_agent_action(
        actor="input_guardrail",
        action="validate_input",
        case_id=raw_case_id,
        decision="PASS" if not quarantine_record else "QUARANTINED",
        details={
            "payload_bytes": len(payload_str.encode("utf-8")),
            "quarantined": bool(quarantine_record),
            "matched_rules": quarantine_record.get("matched_rules") if quarantine_record else [],
        },
        status="COMPLETED",
    )

    return sanitized_payload, quarantine_record
