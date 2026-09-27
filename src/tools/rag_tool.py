"""Agentic RAG Tool for KYC Policy Corpus using Chroma and Sentence Transformers.

Indexes the 7 synthetic KYC policy files in data/policy_corpus/ into a Chroma
collection, splits them by policy sections, and provides semantic similarity search
with metadata citations.
"""

import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure huggingface / sentence-transformers operates offline if model is cached or fails fast
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from src.tools.tool_logging import log_tool_call
from src.observability.tracing import start_custom_span

logger = logging.getLogger(__name__)

CORPUS_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "policy_corpus"
CHROMA_PERSIST_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "chroma_db"

_CHROMA_CLIENT = None
_COLLECTION = None


def _parse_policy_markdown(file_path: Path) -> List[Dict[str, Any]]:
    """Parse a policy markdown file into chunks by section headers."""
    content = file_path.read_text(encoding="utf-8")
    lines = content.split("\n")

    policy_title = ""
    policy_id = file_path.stem.split("_")[0]  # e.g. KYC-001

    chunks: List[Dict[str, Any]] = []
    current_section = "General"
    current_lines: List[str] = []

    for line in lines:
        if line.startswith("# "):
            policy_title = line[2:].strip()
        elif line.startswith("## "):
            if current_lines:
                chunk_text = "\n".join(current_lines).strip()
                if chunk_text:
                    chunks.append({
                        "policy_id": policy_id,
                        "policy_title": policy_title,
                        "section": current_section,
                        "source_file": file_path.name,
                        "text": chunk_text,
                    })
                current_lines = []
            current_section = line[3:].strip()
        else:
            current_lines.append(line)

    if current_lines:
        chunk_text = "\n".join(current_lines).strip()
        if chunk_text:
            chunks.append({
                "policy_id": policy_id,
                "policy_title": policy_title,
                "section": current_section,
                "source_file": file_path.name,
                "text": chunk_text,
            })

    return chunks


def get_policy_collection():
    """Initialize or retrieve the Chroma collection indexed with policy chunks."""
    global _CHROMA_CLIENT, _COLLECTION
    if _COLLECTION is not None:
        return _COLLECTION

    import chromadb
    from chromadb.config import Settings
    from chromadb.utils import embedding_functions

    # Initialize Chroma client
    _CHROMA_CLIENT = chromadb.Client(
        Settings(
            is_persistent=False,
            anonymized_telemetry=False,
        )
    )

    # Use default or miniLM embedding function
    try:
        embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
    except Exception as e:
        logger.warning(f"Could not load SentenceTransformer: {e}. Using default embedding function.")
        embed_fn = embedding_functions.DefaultEmbeddingFunction()

    collection = _CHROMA_CLIENT.get_or_create_collection(
        name="kyc_policy_corpus",
        embedding_function=embed_fn,
    )

    # Index policy documents if empty
    if collection.count() == 0:
        docs: List[str] = []
        metadatas: List[Dict[str, Any]] = []
        ids: List[str] = []

        chunk_counter = 0
        for md_file in sorted(CORPUS_DIR.glob("*.md")):
            if md_file.name == ".gitkeep":
                continue
            chunks = _parse_policy_markdown(md_file)
            for chunk in chunks:
                chunk_id = f"{chunk['policy_id']}_chunk_{chunk_counter}"
                chunk_counter += 1

                # Combine section + text for embedding
                doc_text = f"[{chunk['policy_id']} - {chunk['section']}]\n{chunk['text']}"

                docs.append(doc_text)
                metadatas.append({
                    "policy_id": chunk["policy_id"],
                    "policy_title": chunk["policy_title"],
                    "section": chunk["section"],
                    "source_file": chunk["source_file"],
                })
                ids.append(chunk_id)

        if docs:
            collection.add(
                documents=docs,
                metadatas=metadatas,
                ids=ids,
            )

    _COLLECTION = collection
    return _COLLECTION


def retrieve_policy_chunks(
    query: str,
    top_k: int = 3,
    filter_policy_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieve top-k relevant policy chunks from Chroma vector store.

    Args:
        query: Natural language query (e.g. "What are the passport requirements?").
        top_k: Number of relevant policy chunks to return.
        filter_policy_id: Optional filter for a specific policy ID (e.g. "KYC-001").

    Returns:
        List of dicts with chunk_id, policy_id, policy_title, section, text, source_file, distance.
    """
    start_time = time.perf_counter()
    status = "success"
    error_msg = None
    results_list: List[Dict[str, Any]] = []

    with start_custom_span(
        "rag.retrieve_policy_chunks",
        attributes={"rag.query": query, "rag.top_k": top_k, "rag.filter_policy_id": filter_policy_id or ""},
    ):
        try:
            collection = get_policy_collection()
            where_clause = {"policy_id": filter_policy_id} if filter_policy_id else None

            query_res = collection.query(
                query_texts=[query],
                n_results=top_k,
                where=where_clause,
            )

            if query_res and "documents" in query_res and query_res["documents"]:
                docs = query_res["documents"][0]
                metadatas = query_res["metadatas"][0] if query_res.get("metadatas") else []
                ids = query_res["ids"][0] if query_res.get("ids") else []
                distances = query_res["distances"][0] if query_res.get("distances") else []

                for i, doc_text in enumerate(docs):
                    meta = metadatas[i] if i < len(metadatas) else {}
                    chunk_id = ids[i] if i < len(ids) else f"chunk_{i}"
                    dist = distances[i] if i < len(distances) else 0.0

                    results_list.append({
                        "chunk_id": chunk_id,
                        "policy_id": meta.get("policy_id", "UNKNOWN"),
                        "policy_title": meta.get("policy_title", ""),
                        "section": meta.get("section", ""),
                        "source_file": meta.get("source_file", ""),
                        "text": doc_text,
                        "distance": round(float(dist), 4),
                    })
        except Exception as e:
            status = "error"
            error_msg = str(e)
            logger.error(f"Error querying Chroma policy store: {e}")

        latency_ms = (time.perf_counter() - start_time) * 1000
        log_tool_call(
            agent="policy_agent",
            node="policy_retrieval",
            tool_name="retrieve_policy_chunks",
            args={"query": query, "top_k": top_k, "filter_policy_id": filter_policy_id},
            result=results_list,
            latency_ms=latency_ms,
            status=status,
            error_msg=error_msg,
        )

        return results_list
