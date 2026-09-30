"""Centralized PII Detection, Redaction, and Log Sanitization Engine.

Security Invariant:
  No plaintext identity document numbers (passports, national IDs, licenses, tax IDs)
  or dates of birth (DOBs) may appear in application telemetry, MCP transcripts,
  agent action audit trails, or trace logs.
"""

import json
import logging
import re
from importlib.util import find_spec
from typing import Any, Dict, List, Optional, Set, Union

logger = logging.getLogger(__name__)

# Sensitive dictionary keys targeted for redaction
DOB_KEYS: Set[str] = {
    "dob",
    "date_of_birth",
    "birth_date",
    "year_of_birth",
    "birthdate",
}

ID_DOC_KEYS: Set[str] = {
    "document_id",
    "document_number",
    "document_num",
    "doc_number",
    "passport_number",
    "passport",
    "national_id_number",
    "national_id",
    "ssn",
    "social_security_number",
    "tax_id",
    "id_number",
    "licence_number",
    "license_number",
    "id_doc_number",
    "account_number",
    "card_number",
    "utility_bill_number",
}

# Regex patterns for free-text PII detection
PII_PATTERNS = [
    # Dates of birth / standard dates formatted YYYY-MM-DD or DD/MM/YYYY
    (re.compile(r"\b(19\d{2}|20[0-2]\d)[-/](0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])\b"), "[REDACTED_DATE]"),
    (re.compile(r"\b(0[1-9]|[12]\d|3[01])[-/](0[1-9]|1[0-2])[-/](19\d{2}|20[0-2]\d)\b"), "[REDACTED_DATE]"),
    # SSN pattern (XXX-XX-XXXX or 9 digits)
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    # Synthetic document numbers (e.g. SYNTH-GBR-987211, SYNTH-UTIL-44219) but preserving case IDs (CASE-SYNTH-001)
    (re.compile(r"(?<!CASE-)\bSYNTH-(?:[A-Za-z0-9]+-[A-Za-z0-9]+|[A-Za-z0-9]+)\b"), "[REDACTED_ID]"),
    # Passport & license numbers (1-3 letters + 6-10 alphanumeric)
    (re.compile(r"\b[A-Z]{1,3}[0-9]{6,10}\b"), "[REDACTED_PASSPORT]"),
    # Standalone 9-digit identifiers
    (re.compile(r"\b\d{9}\b"), "[REDACTED_ID]"),
    # Email addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"), "[REDACTED_EMAIL]"),
    # Phone numbers
    (re.compile(r"\b(\+\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[REDACTED_PHONE]"),
]

# Optional Presidio Analyzer / Anonymizer, initialized on first use.
# Constructing AnalyzerEngine loads a spaCy pipeline and costs several seconds,
# so it must not run at import time: this module is imported by the MCP server
# subprocess on every tool call, where that cost exhausts the call timeout.
_PRESIDIO_ANALYZER = None
_PRESIDIO_ANONYMIZER = None
_PRESIDIO_INIT_ATTEMPTED = False

SPACY_MODEL_CANDIDATES = ("en_core_web_lg", "en_core_web_md", "en_core_web_sm")


def _get_presidio_engines():
    """Return (analyzer, anonymizer), initializing them once, or (None, None)."""
    global _PRESIDIO_ANALYZER, _PRESIDIO_ANONYMIZER, _PRESIDIO_INIT_ATTEMPTED

    if _PRESIDIO_INIT_ATTEMPTED:
        return _PRESIDIO_ANALYZER, _PRESIDIO_ANONYMIZER

    _PRESIDIO_INIT_ATTEMPTED = True

    # Presidio's NLP engine needs a spaCy model. Without one installed,
    # AnalyzerEngine spends ten seconds resolving the missing model and then
    # yields no recognizers, so skip it and stay on the regex engine.
    if not any(find_spec(model) for model in SPACY_MODEL_CANDIDATES):
        logger.debug(
            "No spaCy model installed; skipping Presidio and using the "
            "deterministic regex & key-redaction engine."
        )
        return None, None

    try:
        from presidio_analyzer import AnalyzerEngine
        from presidio_anonymizer import AnonymizerEngine

        _PRESIDIO_ANALYZER = AnalyzerEngine()
        _PRESIDIO_ANONYMIZER = AnonymizerEngine()
        logger.info("Presidio Analyzer and Anonymizer initialized successfully.")
    except Exception:
        logger.debug("Presidio engine unavailable; operating with deterministic regex & key-redaction engine.")

    return _PRESIDIO_ANALYZER, _PRESIDIO_ANONYMIZER


def mask_pii_text(text: str) -> str:
    """Mask sensitive PII entities (DOBs, document numbers, SSNs, emails) in free-form text."""
    if not isinstance(text, str) or not text:
        return text

    sanitized = text

    # Apply Presidio if available
    analyzer, anonymizer = _get_presidio_engines()
    if analyzer is not None and anonymizer is not None:
        try:
            results = analyzer.analyze(
                text=text,
                entities=["PHONE_NUMBER", "EMAIL_ADDRESS", "US_SSN", "DATE_TIME", "PASSPORT", "US_DRIVER_LICENSE"],
                language="en",
            )
            anonymized = anonymizer.anonymize(text=text, analyzer_results=results)
            sanitized = anonymized.text
        except Exception as e:
            logger.warning(f"Presidio anonymization error: {e}. Falling back to regex.")

    # Apply deterministic regex patterns
    for pattern, replacement in PII_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)

    return sanitized


def sanitize_for_log(data: Any) -> Any:
    """Recursively redact sensitive identity keys and mask PII in text for audit/telemetry logs.

    Guarantees:
      - Dictionary keys matching DOB or ID documents are masked as REDACTED_DOB / REDACTED_ID.
      - Pre-masked values (e.g. 'P987***321') are preserved.
      - Free-text strings are scanned and sanitized.
      - Arbitrary objects are converted safely without leaking raw attributes.
    """
    if data is None:
        return None

    if isinstance(data, dict):
        sanitized_dict = {}
        for k, v in data.items():
            k_lower = str(k).lower().strip()
            if k_lower in DOB_KEYS:
                if isinstance(v, str) and "*" in v:
                    sanitized_dict[k] = v
                else:
                    sanitized_dict[k] = "REDACTED_DOB"
            elif k_lower in ID_DOC_KEYS:
                if isinstance(v, str) and "*" in v:
                    sanitized_dict[k] = v
                else:
                    sanitized_dict[k] = "REDACTED_ID"
            elif isinstance(v, str):
                sanitized_dict[k] = mask_pii_text(v)
            else:
                sanitized_dict[k] = sanitize_for_log(v)
        return sanitized_dict

    elif isinstance(data, list):
        return [sanitize_for_log(item) for item in data]

    elif isinstance(data, str):
        trimmed = data.strip()
        if (trimmed.startswith("{") and trimmed.endswith("}")) or (trimmed.startswith("[") and trimmed.endswith("]")):
            try:
                parsed = json.loads(trimmed)
                if isinstance(parsed, (dict, list)):
                    sanitized_parsed = sanitize_for_log(parsed)
                    return json.dumps(sanitized_parsed)
            except Exception:
                pass
        return mask_pii_text(data)

    elif isinstance(data, (int, float, bool)):
        return data

    elif hasattr(data, "model_dump"):
        return sanitize_for_log(data.model_dump())

    elif hasattr(data, "__dict__"):
        return sanitize_for_log(data.__dict__)

    return str(data)
