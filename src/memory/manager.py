"""Unified 3-Tier Memory Manager for KYC Copilot.

Coordinates:
  - Tier 1: LangGraph working memory state & in-flight delta tracking
  - Tier 2: SQLite checkpoint episodic memory (session persistence & recovery)
  - Tier 3: LangMem semantic long-term memory (durable facts across sessions)
"""

from pathlib import Path
from typing import Any, Dict, List, Optional

from src.memory.short_term import WorkingMemoryManager
from src.memory.episodic import EpisodicMemoryManager
from src.memory.long_term import SemanticMemoryManager


class MemoryManager:
    """Unified coordinator across Tier 1, Tier 2, and Tier 3 memory layers."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        long_term_path: Optional[Path] = None,
    ):
        self.working = WorkingMemoryManager()
        self.episodic = EpisodicMemoryManager(db_path)
        self.semantic = SemanticMemoryManager(long_term_path)

    def persist_verified_facts(
        self,
        case_id: str,
        facts: List[Dict[str, Any]],
    ) -> List[str]:
        """Persist structured verified facts to Tier-3 LangMem and return memory reference strings."""
        refs: List[str] = []
        for fact in facts:
            key = fact.get("key", "fact")
            self.semantic.save_durable_fact(applicant_id=case_id, key=key, fact_data=fact)
            ref_str = self.working.build_memory_ref(
                category="durable_fact",
                key=key,
                summary=fact.get("fact", str(fact.get("value", ""))),
            )
            refs.append(ref_str)
        return refs

    def recall_case_durable_facts(self, case_id: str) -> List[Dict[str, Any]]:
        """Recall all Tier-3 durable semantic facts for a case/applicant."""
        return self.semantic.recall_durable_facts(applicant_id=case_id)

    def get_search_memory_tool(self, case_id: str):
        """Create a native LangMem search tool for the applicant namespace."""
        return self.semantic.get_search_memory_tool(applicant_id=case_id)

    def get_manage_memory_tool(self, case_id: str):
        """Create a native LangMem management tool for the applicant namespace."""
        return self.semantic.get_manage_memory_tool(applicant_id=case_id)
