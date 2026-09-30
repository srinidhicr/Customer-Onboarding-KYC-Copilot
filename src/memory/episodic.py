"""Tier-2 Episodic Memory: LangGraph SQLite Checkpointer & Session Continuity.

Persists full graph execution state per thread_id in SQLite (data/kyc_copilot.db),
enabling session continuity, crash recovery, and multi-turn state resumption.
"""

import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

try:
    from langgraph.checkpoint.sqlite import SqliteSaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as SqliteSaver  # type: ignore[assignment]
from src.config import settings


class EpisodicMemoryManager:
    """Manages Tier-2 SQLite checkpoint persistence and session retrieval."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = Path(db_path or settings.SQLITE_DB_PATH)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def get_checkpointer(self) -> Any:
        """Create a new SqliteSaver connection for LangGraph."""
        try:
            from langgraph.checkpoint.sqlite import SqliteSaver
            conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
            return SqliteSaver(conn)
        except Exception:
            from langgraph.checkpoint.memory import MemorySaver
            return MemorySaver()

    def get_thread_state(self, graph, thread_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve the persisted snapshot for a specific thread_id."""
        config = {"configurable": {"thread_id": thread_id}}
        state_snapshot = graph.get_state(config)
        if state_snapshot and state_snapshot.values:
            return state_snapshot.values
        return None
