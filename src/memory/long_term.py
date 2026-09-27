"""Tier-3 Semantic Long-Term Memory: LangMem-based persistent memory store.

Provides durable fact storage namespaced strictly by applicant_id, surviving
process restarts and enabling cross-session recall without PII leakage.
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from langgraph.store.base import BaseStore, Item
from langgraph.store.memory import InMemoryStore
import langmem
from langmem import create_manage_memory_tool, create_search_memory_tool

logger = logging.getLogger(__name__)

DEFAULT_STORE_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "langmem_store.json"


class PersistentLangMemStore(InMemoryStore):
    """LangMem-compatible BaseStore that persists namespaces and items to a local JSON store."""

    def __init__(self, storage_file: Path = DEFAULT_STORE_PATH):
        super().__init__()
        self.storage_file = storage_file
        self._load()

    def _load(self) -> None:
        """Load stored memories from disk."""
        if self.storage_file.exists() and self.storage_file.stat().st_size > 0:
            try:
                with open(self.storage_file, "r", encoding="utf-8") as f:
                    entries = json.load(f)
                    for entry in entries:
                        ns = tuple(entry["namespace"])
                        self.put(ns, entry["key"], entry["value"])
            except Exception as e:
                logger.warning(f"Could not load LangMem store from {self.storage_file}: {e}")

    def _save(self) -> None:
        """Persist in-memory store to disk."""
        self.storage_file.parent.mkdir(parents=True, exist_ok=True)
        entries = []
        for ns, key_dict in self._data.items():
            for key, item in key_dict.items():
                entries.append({
                    "namespace": list(ns),
                    "key": key,
                    "value": item.value,
                })
        with open(self.storage_file, "w", encoding="utf-8") as f:
            json.dump(entries, f, indent=2)

    def put(self, namespace: Tuple[str, ...], key: str, value: Dict[str, Any], index: Optional[Any] = None) -> None:
        super().put(namespace, key, value, index=index)
        self._save()


class SemanticMemoryManager:
    """Manages Tier-3 LangMem durable semantic memory with applicant namespace isolation."""

    def __init__(self, store_path: Optional[Path] = None):
        self.store_path = store_path or DEFAULT_STORE_PATH
        self.store = PersistentLangMemStore(self.store_path)

    def _get_namespace(self, applicant_id: str) -> Tuple[str, str]:
        """Construct isolated namespace for an applicant."""
        return ("applicants", applicant_id.strip().upper())

    def save_durable_fact(
        self,
        applicant_id: str,
        key: str,
        fact_data: Dict[str, Any],
    ) -> None:
        """Store a durable verified fact for a specific applicant namespace."""
        namespace = self._get_namespace(applicant_id)
        self.store.put(namespace, key, fact_data)

    def get_durable_fact(
        self,
        applicant_id: str,
        key: str,
    ) -> Optional[Dict[str, Any]]:
        """Retrieve a specific fact by key from the applicant namespace."""
        namespace = self._get_namespace(applicant_id)
        item = self.store.get(namespace, key)
        return item.value if item else None

    def recall_durable_facts(
        self,
        applicant_id: str,
    ) -> List[Dict[str, Any]]:
        """Recall all durable facts for an applicant with strict namespace isolation."""
        namespace = self._get_namespace(applicant_id)
        items = self.store.search(namespace)
        return [item.value for item in items]

    def get_search_memory_tool(self, applicant_id: str):
        """Create a native LangMem search tool bound to this applicant's isolated namespace."""
        namespace = self._get_namespace(applicant_id)
        return create_search_memory_tool(
            namespace=namespace,
            store=self.store,
            name=f"search_memory_{applicant_id.lower().replace('-', '_')}",
        )

    def get_manage_memory_tool(self, applicant_id: str):
        """Create a native LangMem management tool bound to this applicant's isolated namespace."""
        namespace = self._get_namespace(applicant_id)
        return create_manage_memory_tool(
            namespace=namespace,
            store=self.store,
            name=f"manage_memory_{applicant_id.lower().replace('-', '_')}",
        )
