"""MCP Resource definitions for KYC Copilot.

Exposes policy corpus metadata via the kyc-policy://corpus URI.
Semantic retrieval is handled separately by src/tools/rag_tool.py.
"""

import json
from pathlib import Path
from typing import Any, Dict

CORPUS_DIR = Path(__file__).resolve().parent.parent / "data" / "policy_corpus"


def get_policy_corpus_resource() -> Dict[str, Any]:
    """Return metadata about the KYC policy corpus.

    Enumerates the available policy documents without performing semantic retrieval.
    """
    documents = []
    for md_file in sorted(CORPUS_DIR.glob("*.md")):
        stem = md_file.stem  # e.g. KYC-001_customer_identification
        size_bytes = md_file.stat().st_size
        documents.append({
            "document_id": stem,
            "filename": md_file.name,
            "size_bytes": size_bytes,
        })

    return {
        "resource_uri": "kyc-policy://corpus",
        "version": "KYC-2026.09",
        "description": (
            "Synthetic KYC policy corpus. "
            "Use the RAG system for semantic retrieval of specific policy clauses."
        ),
        "document_count": len(documents),
        "documents": documents,
    }
