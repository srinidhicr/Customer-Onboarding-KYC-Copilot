"""Tests for SQLite Checkpointing in LangGraph workflow."""

import tempfile
from pathlib import Path
import pytest
from src.state import create_initial_state
from src.graph import build_kyc_graph, create_sqlite_checkpointer


def test_sqlite_checkpointer_direct_persistence():
    """Verify create_sqlite_checkpointer directly initializes SQLite database (fast component test)."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = str(Path(tmp_dir) / "test_direct.db")
        checkpointer = create_sqlite_checkpointer(db_path)
        try:
            assert checkpointer is not None
            assert Path(db_path).exists()
            # Initialize tables using LangGraph checkpointer setup
            checkpointer.setup()
            cursor = checkpointer.conn.cursor()
            tables = [row[0] for row in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            assert "checkpoints" in tables
        finally:
            # Windows cannot remove the temp directory while the DB file is open.
            checkpointer.conn.close()


@pytest.mark.integration
def test_sqlite_checkpoint_persistence():
    """Verify that full graph state is persisted to SQLite checkpointer across calls."""
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = str(Path(tmp_dir) / "test_checkpoints.db")
        checkpointer = create_sqlite_checkpointer(db_path)
        graph = build_kyc_graph(checkpointer=checkpointer)

        thread_id = "test-thread-checkpoint-001"
        config = {"configurable": {"thread_id": thread_id}}

        initial_state = create_initial_state(
            case_id="CASE-PERSIST-001",
            applicant_data={
                "identity": {"full_name": "Jordan Alex Taylor", "dob": "1988-04-12", "country": "GBR"},
                "documents": [
                    {"type": "PASSPORT", "is_expired": False},
                    {"type": "UTILITY_BILL", "is_expired": False},
                ],
                "risk_profile": {"is_pep": False, "is_sanctioned": False, "risk_score": 10},
            },
            user_intent="full_onboarding",
        )

        # Execute graph
        final_state = graph.invoke(initial_state, config=config)
        assert final_state["decision"] == "ACCEPT"

        # Verify DB file exists and has content
        assert Path(db_path).exists()
        assert Path(db_path).stat().st_size > 0

        # Retrieve checkpointed state using thread config
        retrieved_state = graph.get_state(config)
        assert retrieved_state is not None
        assert retrieved_state.values["case_id"] == "CASE-PERSIST-001"
        assert retrieved_state.values["decision"] == "ACCEPT"
        assert retrieved_state.values["step_count"] == final_state["step_count"]
