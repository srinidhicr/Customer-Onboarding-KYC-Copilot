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
