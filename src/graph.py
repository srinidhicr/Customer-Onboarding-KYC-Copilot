"""LangGraph Multi-Agent StateGraph for KYC Onboarding Copilot."""

import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Union

from langgraph.graph import StateGraph, END
try:
    from langgraph.checkpoint.sqlite import SqliteSaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as SqliteSaver  # type: ignore[assignment]

from src.config import settings
from src.state import OnboardingState
from src.supervisor import run_supervisor
from src.agents.document_agent import run_document_agent
from src.agents.risk_agent import run_risk_agent
from src.agents.policy_agent import run_policy_agent
from src.decision import run_decision_aggregator, run_human_review_gate


def supervisor_router(state: OnboardingState) -> Union[str, List[str]]:
    """Conditional routing edge function following Supervisor decision."""
    routing = state.get("routing_decision", {})
    target = routing.get("target", "all_workers")

    if target == "all_workers":
        # Fan-out to both document and risk verification
        return ["document_agent", "risk_agent"]
    elif target in ["document_agent", "risk_agent", "policy_agent"]:
        return target
    elif target == "human_review":
        return "human_review_gate"
    else:
        # For clarification or unhandled, route to decision aggregator
        return "decision_aggregator"


def post_decision_router(state: OnboardingState) -> Literal["human_review_gate", "__end__"]:
    """Conditional routing edge function following Decision Aggregation."""
    if state.get("requires_human_review", False):
        return "human_review_gate"
    return END


def create_sqlite_checkpointer(db_path: Optional[str] = None) -> Any:
    """Create a LangGraph SQLite checkpointer with directory management."""
    path_str = db_path or settings.SQLITE_DB_PATH
    db_file = Path(path_str)
    db_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        conn = sqlite3.connect(str(db_file), check_same_thread=False)
        return SqliteSaver(conn)
    except Exception:
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()


def build_kyc_graph(checkpointer: Optional[Any] = None):
    """Construct and compile the KYC Onboarding Multi-Agent LangGraph."""
    workflow = StateGraph(OnboardingState)

    # Add all nodes
    workflow.add_node("supervisor", run_supervisor)
    workflow.add_node("document_agent", run_document_agent)
    workflow.add_node("risk_agent", run_risk_agent)
    workflow.add_node("policy_agent", run_policy_agent)
    workflow.add_node("decision_aggregator", run_decision_aggregator)
    workflow.add_node("human_review_gate", run_human_review_gate)

    # Set entry point
    workflow.set_entry_point("supervisor")

    # Conditional routing from supervisor
    workflow.add_conditional_edges(
        "supervisor",
        supervisor_router,
        {
            "document_agent": "document_agent",
            "risk_agent": "risk_agent",
            "policy_agent": "policy_agent",
            "decision_aggregator": "decision_aggregator",
            "human_review_gate": "human_review_gate",
        },
    )

    # Worker edges converging to decision aggregator
    workflow.add_edge("document_agent", "decision_aggregator")
    workflow.add_edge("risk_agent", "decision_aggregator")
    workflow.add_edge("policy_agent", "decision_aggregator")

    # Post-decision conditional routing
    workflow.add_conditional_edges(
        "decision_aggregator",
        post_decision_router,
        {
            "human_review_gate": "human_review_gate",
            END: END,
        },
    )

    # Human review leads to termination
    workflow.add_edge("human_review_gate", END)

    if checkpointer is not None:
        return workflow.compile(checkpointer=checkpointer)
    return workflow.compile()
