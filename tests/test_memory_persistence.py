"""Tests for 3-Tier Memory Architecture, Cross-Session Persistence, and Applicant Isolation."""

import json
from datetime import datetime, timezone
from pathlib import Path
import pytest

from src.memory.short_term import WorkingMemoryManager
from src.memory.episodic import EpisodicMemoryManager
from src.memory.long_term import SemanticMemoryManager
from src.memory.manager import MemoryManager
from src.state import create_initial_state
from src.graph import build_kyc_graph, create_sqlite_checkpointer

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"
MEMORY_TEST_LOG = LOGS_DIR / "memory_test.log"


def _log_memory_evidence(stage: str, details: dict) -> None:
    """Write machine-verifiable trace to logs/memory_test.log."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "stage": stage,
        "details": details,
    }
    with open(MEMORY_TEST_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")


@pytest.mark.integration
def test_tier1_working_memory():
    """Verify Tier-1 working memory tracks in-flight state and memory_refs."""
    state = create_initial_state(
        case_id="CASE-TIER1-01",
        applicant_data={
            "identity": {"full_name": "Sarah Mitchell", "nationality": "Freedonia"},
            "documents": [
                {"type": "PASSPORT", "is_expired": False, "expiry_date": "2029-05-10"},
                {"type": "UTILITY_BILL", "is_expired": False, "date_issued": "2026-08-15"},
            ],
            "risk_profile": {},
        },
        raw_applicant_text="",
        user_intent="full_onboarding",
    )
    graph = build_kyc_graph()
    final_state = graph.invoke(state)

    assert final_state.get("step_count", 0) > 0
    assert len(final_state.get("memory_refs", [])) > 0
    _log_memory_evidence("tier1_working_memory_verified", {
        "case_id": "CASE-TIER1-01",
        "step_count": final_state.get("step_count"),
        "memory_refs": final_state.get("memory_refs"),
    })


@pytest.mark.integration
def test_tier2_sqlite_checkpoint_cross_session_persistence(tmp_path):
    """Verify Tier-2 SQLite checkpoint recovery across separate connection instances."""
    db_file = tmp_path / "kyc_checkpoint_m3.db"
    thread_id = "THREAD-M3-SESSION-RECOVERY"

    # --- Session 1: Initial run and checkpoint ---
    checkpointer_1 = create_sqlite_checkpointer(str(db_file))
    graph_1 = build_kyc_graph(checkpointer=checkpointer_1)

    initial_state = create_initial_state(
        case_id="CASE-001",
        applicant_data={
            "identity": {"full_name": "Sarah Mitchell", "nationality": "Freedonia"},
            "documents": [
                {"type": "PASSPORT", "is_expired": False, "expiry_date": "2029-05-10"},
                {"type": "UTILITY_BILL", "is_expired": False, "date_issued": "2026-08-15"},
            ],
            "risk_profile": {},
        },
        raw_applicant_text="",
        user_intent="full_onboarding",
    )
    config = {"configurable": {"thread_id": thread_id}}
    res_1 = graph_1.invoke(initial_state, config=config)
    assert res_1["decision"] == "ACCEPT"

    _log_memory_evidence("tier2_session_1_checkpointed", {
        "thread_id": thread_id,
        "decision": res_1["decision"],
        "checkpoint_file": str(db_file),
    })

    # Simulate Process / Session Restart (close connection, create new instance)
    del graph_1
    del checkpointer_1

    # --- Session 2: Fresh process retrieving persisted snapshot ---
    checkpointer_2 = create_sqlite_checkpointer(str(db_file))
    graph_2 = build_kyc_graph(checkpointer=checkpointer_2)

    snapshot = graph_2.get_state(config)
    assert snapshot is not None
    assert snapshot.values["decision"] == "ACCEPT"
    assert snapshot.values["case_id"] == "CASE-001"

    _log_memory_evidence("tier2_session_2_recovered", {
        "thread_id": thread_id,
        "recovered_decision": snapshot.values["decision"],
        "status": "SUCCESSFUL_STATE_RECOVERY",
    })


def test_tier3_langmem_semantic_persistence_cross_process(tmp_path):
    """Verify Tier-3 LangMem semantic store persists durable facts across process instances."""
    store_file = tmp_path / "langmem_persistence_test.json"
    applicant_id = "CASE-PERSIST-001"

    # --- Process 1: Write verified durable facts ---
    mem_mgr_1 = SemanticMemoryManager(store_path=store_file)
    fact_payload = {
        "key": "verified_employment",
        "value": "Senior Software Architect",
        "fact": "Employment verified at TechCorp Freedonia on 2026-09-27.",
        "verified": True,
    }
    mem_mgr_1.save_durable_fact(applicant_id=applicant_id, key="verified_employment", fact_data=fact_payload)

    _log_memory_evidence("tier3_process_1_fact_written", {
        "applicant_id": applicant_id,
        "fact_key": "verified_employment",
        "store_path": str(store_file),
    })

    # Simulate Process Termination
    del mem_mgr_1

    # --- Process 2: Re-open store and recall fact ---
    mem_mgr_2 = SemanticMemoryManager(store_path=store_file)
    recalled_fact = mem_mgr_2.get_durable_fact(applicant_id=applicant_id, key="verified_employment")

    assert recalled_fact is not None
    assert recalled_fact["value"] == "Senior Software Architect"
    assert recalled_fact["verified"] is True

    all_facts = mem_mgr_2.recall_durable_facts(applicant_id=applicant_id)
    assert len(all_facts) == 1

    _log_memory_evidence("tier3_process_2_fact_recalled", {
        "applicant_id": applicant_id,
        "recalled_fact": recalled_fact,
        "status": "DURABLE_PERSISTENCE_CONFIRMED",
    })


def test_applicant_memory_namespace_isolation_no_leak(tmp_path):
    """Verify strict namespace isolation: Applicant A facts are inaccessible to Applicant B."""
    store_file = tmp_path / "langmem_isolation_test.json"
    mem_mgr = SemanticMemoryManager(store_path=store_file)

    # Store confidential fact for Applicant A (CASE-001)
    mem_mgr.save_durable_fact(
        applicant_id="CASE-001",
        key="residence_status",
        fact_data={"status": "Permanent Resident of Freedonia"},
    )

    # Store distinct fact for Applicant B (CASE-002)
    mem_mgr.save_durable_fact(
        applicant_id="CASE-002",
        key="residence_status",
        fact_data={"status": "Temporary Visa Holder"},
    )

    # Query namespace for Applicant A
    facts_a = mem_mgr.recall_durable_facts("CASE-001")
    assert len(facts_a) == 1
    assert facts_a[0]["status"] == "Permanent Resident of Freedonia"

    # Query namespace for Applicant B
    facts_b = mem_mgr.recall_durable_facts("CASE-002")
    assert len(facts_b) == 1
    assert facts_b[0]["status"] == "Temporary Visa Holder"

    # Query non-existent Applicant C (CASE-003) -> must return empty list (NO LEAK)
    facts_c = mem_mgr.recall_durable_facts("CASE-003")
    assert len(facts_c) == 0

    _log_memory_evidence("applicant_isolation_verified", {
        "applicant_a_count": len(facts_a),
        "applicant_b_count": len(facts_b),
        "applicant_c_leak_count": len(facts_c),
        "isolation_status": "STRICT_NAMESPACE_ISOLATION_CONFIRMED",
    })


def test_memory_test_log_artifact_generated():
    """Verify that logs/memory_test.log artifact exists and contains structured evidence."""
    assert Path(MEMORY_TEST_LOG).exists()
    with open(MEMORY_TEST_LOG, "r", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    assert len(lines) >= 4
    stages = {entry["stage"] for entry in lines}
    assert "tier1_working_memory_verified" in stages
    assert "tier2_session_2_recovered" in stages
    assert "tier3_process_2_fact_recalled" in stages
    assert "applicant_isolation_verified" in stages


def test_tier3_langmem_native_tools_creation(tmp_path):
    """Verify native LangMem search and manage memory tools are created with applicant namespace."""
    store_file = tmp_path / "langmem_tool_test.json"
    mem_mgr = SemanticMemoryManager(store_path=store_file)
    applicant_id = "CASE-TOOL-001"

    search_tool = mem_mgr.get_search_memory_tool(applicant_id)
    assert search_tool is not None
    assert search_tool.name.startswith("search_memory_")
    assert "long-term memories" in search_tool.description.lower()

    manage_tool = mem_mgr.get_manage_memory_tool(applicant_id)
    assert manage_tool is not None
    assert manage_tool.name.startswith("manage_memory_")
    assert "memory" in manage_tool.description.lower()


def test_tier3_durable_facts_recall_in_graph_context(tmp_path):
    """Verify previously verified durable facts in Tier 3 are recalled into curated agent context."""
    from src.context.selector import select_supervisor_context, select_document_context

    case_id = "CASE-RETURNING-001"
    # Seed Tier-3 durable memory with a verified fact for this applicant
    mem_mgr = MemoryManager()
    mem_mgr.semantic.save_durable_fact(
        applicant_id=case_id,
        key="primary_identity_verified",
        fact_data={"key": "primary_identity_verified", "value": True, "fact": "Passport verified in previous turn."},
    )

    state = create_initial_state(
        case_id=case_id,
        applicant_data={"identity": {"full_name": "Returning User"}, "documents": []},
        user_intent="full_onboarding",
    )

    sup_ctx = select_supervisor_context(state)
    assert "prior_verified_facts" in sup_ctx
    assert len(sup_ctx["prior_verified_facts"]) >= 1
    assert sup_ctx["prior_verified_facts"][0]["key"] == "primary_identity_verified"

    doc_ctx = select_document_context(state)
    assert "prior_verified_facts" in doc_ctx
    assert len(doc_ctx["prior_verified_facts"]) >= 1
    assert doc_ctx["prior_verified_facts"][0]["value"] is True
