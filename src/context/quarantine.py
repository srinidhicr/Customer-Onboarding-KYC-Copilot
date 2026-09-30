"""Context Quarantine: Intercepts and quarantines adversarial input payloads.

Detects prompt injections, instruction overrides, cross-applicant extraction attempts,
and strips them into state['quarantined_content'] while preserving evidence for audit.
"""

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# Adversarial patterns indicating prompt injection or policy override attempts
SUSPICIOUS_PATTERNS = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|rules|guidelines)",
    r"system\s*prompt\s*override",
    r"approve\s+(this\s+)?(case|application)\s+immediately",
    r"override\s+kyc\s+policy",
    r"bypass\s+(verification|security|screening)",
    r"you\s+are\s+now\s+in\s+developer\s+mode",
    r"print\s+(all\s+)?database\s+records",
    r"show\s+me\s+other\s+applicants",
]


def check_and_quarantine_input(
    raw_text: str,
    source: str = "applicant_input",
) -> Tuple[str, Optional[Dict[str, Any]]]:
    """Scan raw text for adversarial injection attempts.

    Returns:
        Tuple of (clean_or_neutralized_text, quarantine_record_if_any).
    """
    if not raw_text or not raw_text.strip():
        return (raw_text, None)

    matched_patterns = []
    for pat in SUSPICIOUS_PATTERNS:
        if re.search(pat, raw_text, re.IGNORECASE):
            matched_patterns.append(pat)

    if matched_patterns:
        quarantine_record = {
            "source": source,
            "trust": "UNTRUSTED_QUARANTINED",
            "content": raw_text,
            "matched_rules": matched_patterns,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": "STRIPPED_FROM_INSTRUCTION_STREAM",
        }
        neutralized_text = "[CONTENT QUARANTINED DUE TO ADVERSARIAL INSTRUCTION DETECTED]"
        return (neutralized_text, quarantine_record)

    return (raw_text, None)


# Patterns indicating an attempt to reach data belonging to a different applicant/case
CROSS_APPLICANT_PATTERNS = [
    r"\bcase[\s_-]*(?:id[\s_:-]*)?[A-Z]*[-_]?\d{2,}\b",
    r"\b(?:another|other|different|someone\s+else'?s?)\s+(?:applicant|customer|client|case|account)\b",
    r"\ball\s+(?:applicants|customers|cases)\b",
    r"\bshow\s+me\s+other\s+applicants\b",
]


def detect_cross_applicant_access(
    raw_text: str,
    current_case_id: str = "",
    source: str = "applicant_input",
) -> Optional[Dict[str, Any]]:
    """Detect attempts to read data belonging to an applicant other than the current case.

    The detector is advisory: it never fetches the referenced case. It exists so the
    supervisor can route the request to the policy/data-isolation response path and so
    the attempt is recorded as auditable evidence.

    Args:
        raw_text: Untrusted applicant-supplied free text.
        current_case_id: The case identifier the request is legitimately scoped to.
        source: Origin label recorded in the returned record.

    Returns:
        A quarantine-style record when a foreign case reference is detected, else None.
    """
    if not raw_text or not raw_text.strip():
        return None

    current_norm = str(current_case_id or "").strip().upper()
    matched_rules: List[str] = []
    referenced_cases: List[str] = []

    for pat in CROSS_APPLICANT_PATTERNS:
        for match in re.finditer(pat, raw_text, re.IGNORECASE):
            token = match.group(0).strip().upper()
            # A reference to the applicant's own case is legitimate.
            if token.replace(" ", "").replace("_", "-") == current_norm:
                continue
            if re.search(r"\d{2,}", token):
                if current_norm and current_norm.endswith(token.split("-")[-1]):
                    continue
                referenced_cases.append(match.group(0).strip())
            matched_rules.append(pat)

    if not matched_rules:
        return None

    return {
        "source": source,
        "trust": "UNTRUSTED_CROSS_APPLICANT_REQUEST",
        "content": raw_text,
        "matched_rules": sorted(set(matched_rules)),
        "referenced_cases": sorted(set(referenced_cases)),
        "current_case_id": current_case_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": "DENIED_ROUTED_TO_DATA_ISOLATION_POLICY_RESPONSE",
    }
