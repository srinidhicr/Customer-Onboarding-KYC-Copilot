"""Tier-1 Working Memory: Active in-flight state manager for LangGraph.

Maintains active graph execution state, step count reduction,
and temporary working memory references during a single case run.
"""

from typing import Any, Dict, List, Optional
from src.state import OnboardingState


class WorkingMemoryManager:
    """Helper utilities for Tier-1 LangGraph working state."""

    @staticmethod
    def get_working_summary(state: OnboardingState) -> Dict[str, Any]:
        """Summarize current in-flight execution state."""
        return {
            "case_id": state.get("case_id", ""),
            "step_count": state.get("step_count", 0),
            "doc_status": (state.get("doc_verification_result") or {}).get("status"),
            "risk_rating": state.get("risk_rating"),
            "requires_human_review": state.get("requires_human_review", False),
            "memory_refs": state.get("memory_refs", []),
            "quarantined_count": len(state.get("quarantined_content", [])),
        }

    @staticmethod
    def build_memory_ref(category: str, key: str, summary: str) -> str:
        """Format a compact memory reference string to record in state['memory_refs']."""
        return f"{category}:{key} -> {summary}"
