"""Agentic RAG Tool for KYC Policy Corpus using Chroma and Sentence Transformers.

Indexes the 7 synthetic KYC policy files in data/policy_corpus/ into a Chroma
collection, splits them by policy sections, and provides semantic similarity search
with metadata citations.

Chroma is the primary vector store. Its native index (chroma-hnswlib / the Rust
bindings) is a compiled extension that can fail to load or crash on some hosts.
When that happens, `LocalPolicyIndex` serves the same query in-process: the same
chunks, the same Sentence Transformers embeddings and the same citation metadata,
scored with a NumPy cosine similarity instead of an approximate-nearest-neighbour
index. The corpus is 7 documents, so an exact scan is cheap and the retrieved
chunks are equivalent.

Which backend answered a query is recorded per call in `logs/tool_calls.jsonl`
under `backend`, so degraded retrieval is always visible in the evidence.
"""

import logging
import os
import re
import subprocess
import sys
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
_LOCAL_INDEX = None
_ACTIVE_BACKEND = "uninitialized"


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


def load_policy_chunks() -> List[Dict[str, Any]]:
    """Parse every policy document in the corpus into section chunks."""
    chunks: List[Dict[str, Any]] = []
    for md_file in sorted(CORPUS_DIR.glob("*.md")):
        if md_file.name == ".gitkeep":
            continue
        chunks.extend(_parse_policy_markdown(md_file))
    return chunks


def _chunk_id(index: int, chunk: Dict[str, Any]) -> str:
    """Stable identifier for a chunk, shared by both retrieval backends."""
    return f"{chunk['policy_id']}_chunk_{index}"


def _embedding_text(chunk: Dict[str, Any]) -> str:
    """The text actually embedded for a chunk, shared by both backends."""
    return f"[{chunk['policy_id']} - {chunk['section']}]\n{chunk['text']}"


class LocalPolicyIndex:
    """Exact in-process cosine-similarity index over the policy corpus.

    Used only when Chroma's compiled vector index is unavailable. It reuses the
    Sentence Transformers model, the chunking and the citation metadata, so the
    retrieved chunks and their ordering match what Chroma would return for this
    corpus size; only the nearest-neighbour search is exact rather than
    approximate. Distance is reported as cosine distance (1 - similarity) to keep
    the same scale as the Chroma result.
    """

    def __init__(self, chunks: List[Dict[str, Any]], model_name: str = "all-MiniLM-L6-v2") -> None:
        import numpy as np
        from sentence_transformers import SentenceTransformer

        self._np = np
        self.chunks = chunks
        self.ids = [_chunk_id(i, c) for i, c in enumerate(chunks)]
        self.documents = [_embedding_text(c) for c in chunks]

        self.model = SentenceTransformer(model_name)
        matrix = np.asarray(self.model.encode(self.documents), dtype="float32")
        norms = np.linalg.norm(matrix, axis=1, keepdims=True)
        self.matrix = matrix / np.clip(norms, 1e-12, None)

    def __len__(self) -> int:
        return len(self.chunks)

    def query(
        self,
        query: str,
        top_k: int = 3,
        filter_policy_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return the top-k most similar chunks, optionally filtered by policy ID."""
        np = self._np
        candidates = list(range(len(self.chunks)))
        if filter_policy_id:
            candidates = [
                i for i in candidates
                if self.chunks[i].get("policy_id") == filter_policy_id
            ]
        if not candidates:
            return []

        vector = np.asarray(self.model.encode([query]), dtype="float32")[0]
        vector = vector / max(float(np.linalg.norm(vector)), 1e-12)
        similarities = self.matrix[candidates] @ vector

        order = np.argsort(-similarities)[: max(top_k, 0)]
        results: List[Dict[str, Any]] = []
        for rank in order:
            idx = candidates[int(rank)]
            chunk = self.chunks[idx]
            results.append({
                "chunk_id": self.ids[idx],
                "policy_id": chunk.get("policy_id", "UNKNOWN"),
                "policy_title": chunk.get("policy_title", ""),
                "section": chunk.get("section", ""),
                "source_file": chunk.get("source_file", ""),
                "text": self.documents[idx],
                "distance": round(1.0 - float(similarities[int(rank)]), 4),
            })
        return results


def get_local_policy_index() -> LocalPolicyIndex:
    """Build or return the in-process fallback index."""
    global _LOCAL_INDEX
    if _LOCAL_INDEX is None:
        _LOCAL_INDEX = LocalPolicyIndex(load_policy_chunks())
        logger.warning(
            "Chroma native vector index unavailable; serving policy retrieval from "
            "the in-process NumPy index over %d chunks.",
            len(_LOCAL_INDEX),
        )
    return _LOCAL_INDEX


def get_active_backend() -> str:
    """Name of the retrieval backend that last served a query."""
    return _ACTIVE_BACKEND


# One-shot probe of Chroma's compiled vector index. A crash in that extension
# terminates the process, so it cannot be caught with try/except in-process; the
# probe runs in a child process and its verdict is cached for this process.
_CHROMA_PROBE_SOURCE = """
import chromadb
from chromadb.config import Settings
client = chromadb.Client(Settings(is_persistent=False, anonymized_telemetry=False))
collection = client.get_or_create_collection(name='chroma_probe_collection')
collection.add(documents=['probe'], ids=['probe-1'], embeddings=[[0.1] * 8])
assert collection.query(query_embeddings=[[0.1] * 8], n_results=1)['ids'][0]
"""


_CHROMA_NATIVE_OK: Optional[bool] = None


def chroma_native_index_available(force_recheck: bool = False) -> bool:
    """Whether Chroma's compiled vector index can index and query on this host."""
    global _CHROMA_NATIVE_OK
    if _CHROMA_NATIVE_OK is not None and not force_recheck:
        return _CHROMA_NATIVE_OK

    try:
        completed = subprocess.run(
            [sys.executable, "-c", _CHROMA_PROBE_SOURCE],
            capture_output=True,
            timeout=180,
        )
        _CHROMA_NATIVE_OK = completed.returncode == 0
        if not _CHROMA_NATIVE_OK:
            logger.warning(
                "Chroma native vector index probe failed (exit %s): %s",
                completed.returncode,
                (completed.stderr or b"").decode("utf-8", "replace").strip()[-300:] or "process terminated",
            )
    except Exception as e:
        _CHROMA_NATIVE_OK = False
        logger.warning(f"Chroma native vector index probe could not run: {e}")

    return _CHROMA_NATIVE_OK


def get_policy_collection():
    """Initialize or retrieve the Chroma collection indexed with policy chunks.

    Raises:
        RuntimeError: If Chroma's compiled vector index is unusable on this host.
    """
    global _CHROMA_CLIENT, _COLLECTION
    if _COLLECTION is not None:
        return _COLLECTION

    if not chroma_native_index_available():
        raise RuntimeError(
            "Chroma native vector index is unavailable on this host; "
            "policy retrieval will use the in-process NumPy index."
        )

    import chromadb
    from chromadb.config import Settings
    from chromadb.utils import embedding_functions

    _CHROMA_CLIENT = chromadb.Client(
        Settings(
            is_persistent=False,
            anonymized_telemetry=False,
        )
    )

    embed_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
        model_name="all-MiniLM-L6-v2"
    )

    collection = _CHROMA_CLIENT.get_or_create_collection(
        name="kyc_policy_corpus",
        embedding_function=embed_fn,
    )

    # Index policy documents if empty
    if collection.count() == 0:
        chunks = load_policy_chunks()
        docs = [_embedding_text(c) for c in chunks]
        ids = [_chunk_id(i, c) for i, c in enumerate(chunks)]
        metadatas = [
            {
                "policy_id": c["policy_id"],
                "policy_title": c["policy_title"],
                "section": c["section"],
                "source_file": c["source_file"],
            }
            for c in chunks
        ]

        if docs:
            collection.add(documents=docs, metadatas=metadatas, ids=ids)

    _COLLECTION = collection
    return _COLLECTION


def _query_chroma(collection, query: str, top_k: int, filter_policy_id: Optional[str]) -> List[Dict[str, Any]]:
    """Normalize a Chroma query response into the shared chunk shape."""
    where_clause = {"policy_id": filter_policy_id} if filter_policy_id else None
    query_res = collection.query(
        query_texts=[query],
        n_results=top_k,
        where=where_clause,
    )

    results: List[Dict[str, Any]] = []
    if not query_res or not query_res.get("documents"):
        return results

    docs = query_res["documents"][0]
    metadatas = query_res["metadatas"][0] if query_res.get("metadatas") else []
    ids = query_res["ids"][0] if query_res.get("ids") else []
    distances = query_res["distances"][0] if query_res.get("distances") else []

    for i, doc_text in enumerate(docs):
        meta = metadatas[i] if i < len(metadatas) else {}
        results.append({
            "chunk_id": ids[i] if i < len(ids) else f"chunk_{i}",
            "policy_id": meta.get("policy_id", "UNKNOWN"),
            "policy_title": meta.get("policy_title", ""),
            "section": meta.get("section", ""),
            "source_file": meta.get("source_file", ""),
            "text": doc_text,
            "distance": round(float(distances[i] if i < len(distances) else 0.0), 4),
        })
    return results


def retrieve_policy_chunks(
    query: str,
    top_k: int = 3,
    filter_policy_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Retrieve the top-k relevant policy chunks for a query.

    Chroma serves the query when its compiled vector index is usable on this host;
    otherwise the in-process NumPy index over the same embeddings serves it. The
    backend that answered is recorded in the tool log.

    Args:
        query: Natural language query (e.g. "What are the passport requirements?").
        top_k: Number of relevant policy chunks to return.
        filter_policy_id: Optional filter for a specific policy ID (e.g. "KYC-001").

    Returns:
        List of dicts with chunk_id, policy_id, policy_title, section, text, source_file, distance.
    """
    global _ACTIVE_BACKEND

    start_time = time.perf_counter()
    status = "success"
    error_msg = None
    backend = "chroma"
    results_list: List[Dict[str, Any]] = []

    with start_custom_span(
        "rag.retrieve_policy_chunks",
        attributes={"rag.query": query, "rag.top_k": top_k, "rag.filter_policy_id": filter_policy_id or ""},
    ):
        try:
            results_list = _query_chroma(get_policy_collection(), query, top_k, filter_policy_id)
        except Exception as chroma_error:
            backend = "local_numpy_fallback"
            logger.warning(f"Chroma policy retrieval unavailable, falling back: {chroma_error}")
            try:
                results_list = get_local_policy_index().query(query, top_k, filter_policy_id)
            except Exception as fallback_error:
                status = "error"
                error_msg = f"chroma: {chroma_error}; fallback: {fallback_error}"
                logger.error(f"Policy retrieval failed on both backends: {error_msg}")

        _ACTIVE_BACKEND = backend if status == "success" else "unavailable"

        latency_ms = (time.perf_counter() - start_time) * 1000
        log_tool_call(
            agent="policy_agent",
            node="policy_retrieval",
            tool_name="retrieve_policy_chunks",
            args={
                "query": query,
                "top_k": top_k,
                "filter_policy_id": filter_policy_id,
                "backend": backend,
            },
            result=results_list,
            latency_ms=latency_ms,
            status=status,
            error_msg=error_msg,
        )

        return results_list
