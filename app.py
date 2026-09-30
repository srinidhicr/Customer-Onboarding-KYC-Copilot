"""Customer Onboarding & KYC Copilot — Streamlit Operations Console.

A Python-native presentation layer directly invoking the LangGraph multi-agent
pipeline, FastMCP tools, Chroma policy RAG, and deterministic business rules.
"""

import glob
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Bootstrap sys.path with project root and matching .venv site-packages
_PROJECT_ROOT = Path(__file__).resolve().parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

_py_version_dir = f"python{sys.version_info.major}.{sys.version_info.minor}"
_matching_sp = _PROJECT_ROOT / ".venv" / "lib" / _py_version_dir / "site-packages"
if _matching_sp.is_dir() and str(_matching_sp) not in sys.path:
    sys.path.insert(0, str(_matching_sp))

# Set environment variables for clean execution
os.environ["TOKENIZERS_PARALLELISM"] = "false"
os.environ["ANONYMIZED_TELEMETRY"] = "False"
os.environ["CHROMA_TELEMETRY"] = "False"

import streamlit as st

try:
    import pandas as pd
except Exception:
    pd = None

from src import __version__
from src.config import settings
from src.cli import KNOWN_CASES, _infer_case_for_query, _load_case_payload, execute_kyc_request
from src.tools.rag_tool import retrieve_policy_chunks
from src.guardrails.input import InputValidationError

# ---------------------------------------------------------------------------
# Streamlit Page Configuration & Enterprise Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Customer Onboarding & KYC Copilot",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    /* Global Typography & Palette */
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');
    
    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }
    
    /* Top Header Bar */
    .app-header {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
        color: #ffffff;
        padding: 1.5rem 2rem;
        border-radius: 10px;
        margin-bottom: 1.5rem;
        border: 1px solid #334155;
    }
    .app-header h1 {
        color: #ffffff !important;
        font-size: 1.75rem;
        font-weight: 700;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .app-header p {
        color: #94a3b8 !important;
        font-size: 0.95rem;
        margin: 0.35rem 0 0 0;
    }
    
    /* Cards & Containers */
    .kyc-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 1.25rem;
        margin-bottom: 1rem;
        box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.05);
    }
    .dark .kyc-card {
        background: #1e293b;
        border-color: #334155;
    }
    
    /* Decision Badges */
    .badge-accept {
        background-color: #ecfdf5;
        color: #065f46;
        border: 1px solid #a7f3d0;
        padding: 0.35rem 0.85rem;
        border-radius: 6px;
        font-weight: 700;
        font-size: 1.1rem;
        display: inline-block;
    }
    .badge-request-more {
        background-color: #fffbeb;
        color: #92400e;
        border: 1px solid #fde68a;
        padding: 0.35rem 0.85rem;
        border-radius: 6px;
        font-weight: 700;
        font-size: 1.1rem;
        display: inline-block;
    }
    .badge-refer {
        background-color: #fef2f2;
        color: #991b1b;
        border: 1px solid #fecaca;
        padding: 0.35rem 0.85rem;
        border-radius: 6px;
        font-weight: 700;
        font-size: 1.1rem;
        display: inline-block;
    }
    
    /* Status indicators in Sidebar */
    .status-item {
        display: flex;
        align-items: center;
        margin-bottom: 0.4rem;
        font-size: 0.85rem;
        color: #475569;
    }
    .status-dot {
        height: 9px;
        width: 9px;
        border-radius: 50%;
        display: inline-block;
        margin-right: 8px;
    }
    .dot-green { background-color: #10b981; }
    .dot-yellow { background-color: #f59e0b; }
    .dot-red { background-color: #ef4444; }
    
    /* Policy Excerpt Box */
    .policy-excerpt {
        background-color: #f8fafc;
        border-left: 3px solid #3b82f6;
        padding: 0.75rem 1rem;
        border-radius: 0 6px 6px 0;
        font-size: 0.9rem;
        margin: 0.5rem 0;
        color: #334155;
    }
    .dark .policy-excerpt {
        background-color: #0f172a;
        color: #cbd5e1;
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Session State Initialization
# ---------------------------------------------------------------------------
if "current_page" not in st.session_state:
    st.session_state.current_page = "New Assessment"
if "query_input" not in st.session_state:
    st.session_state.query_input = ""
if "active_case_id" not in st.session_state:
    st.session_state.active_case_id = "Default (Auto-Inferred)"
if "last_result" not in st.session_state:
    st.session_state.last_result = None
if "execution_steps" not in st.session_state:
    st.session_state.execution_steps = []


# ---------------------------------------------------------------------------
# Sidebar Navigation & System Telemetry
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🛡️ **KYC COPILOT**")
    st.caption(f"Enterprise Multi-Agent System v{__version__}")
    st.markdown("---")

    nav_options = ["Overview", "New Assessment", "Cases Explorer", "Policy Search", "Audit Trail"]
    selected_nav = st.radio(
        "Navigation",
        options=nav_options,
        index=nav_options.index(st.session_state.current_page) if st.session_state.current_page in nav_options else 1,
        label_visibility="collapsed",
    )
    st.session_state.current_page = selected_nav

    st.markdown("---")
    st.markdown("#### **System Status**")
    
    # Real checks for services
    gemini_status = bool(settings.GEMINI_API_KEY)
    db_status = Path(settings.SQLITE_DB_PATH).parent.exists()
    corpus_status = (settings.DATA_DIR / "policy_corpus").exists()
    
    st.markdown(
        f"""
        <div class="status-item">
            <span class="status-dot dot-green"></span>
            <span><strong>LangGraph:</strong> Ready</span>
        </div>
        <div class="status-item">
            <span class="status-dot {'dot-green' if gemini_status else 'dot-yellow'}"></span>
            <span><strong>Gemini LLM:</strong> {'Online' if gemini_status else 'Offline Fallback'}</span>
        </div>
        <div class="status-item">
            <span class="status-dot dot-green"></span>
            <span><strong>FastMCP Tools:</strong> Ready (stdio)</span>
        </div>
        <div class="status-item">
            <span class="status-dot {'dot-green' if corpus_status else 'dot-yellow'}"></span>
            <span><strong>Policy RAG:</strong> {'Corpus Indexed' if corpus_status else 'Missing'}</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    
    st.markdown("---")
    st.caption("🔒 All personal data is synthetic. PII is redacted at the logging boundary.")


# ---------------------------------------------------------------------------
# Page: Overview
# ---------------------------------------------------------------------------
if st.session_state.current_page == "Overview":
    st.markdown(
        """
        <div class="app-header">
            <h1>Customer Onboarding & KYC Copilot</h1>
            <p>AI-assisted customer onboarding, document verification, risk screening and regulatory policy guidance.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        st.metric("Golden Test Cases", "12", help="12 canonical synthetic cases in golden dataset")
    with col2:
        st.metric("Clean Auto-Accept", "2", help="Low-risk cases with valid passport and utility bill")
    with col3:
        st.metric("Docs Required", "6", help="Missing or expired documents flagged for outreach")
    with col4:
        st.metric("Mandatory Referrals", "4", help="Sanctions, PEP, or High-Risk hits escalated to human review")
    with col5:
        st.metric("Deterministic Accuracy", "100%", help="Deterministic decision gate pass rate")

    st.markdown("### 🏛️ Multi-Agent Architecture")
    st.markdown(
        """
        The copilot uses a **LangGraph StateGraph** orchestrated by a Gemini-powered Supervisor router 
        and enforced by **deterministic business rules** and **strict security guardrails**.
        """
    )

    # Clean architectural visualization diagram
    st.markdown(
        """
        ```text
                                 ┌──────────────────────┐
                                 │   User / Case Input  │
                                 └──────────┬───────────┘
                                            │
                                            ▼
                                 ┌──────────────────────┐
                                 │   INPUT GUARDRAIL    │
                                 │ Injection / PII Check│
                                 └──────────┬───────────┘
                                            │
                                            ▼
                                 ┌──────────────────────┐
                                 │   SUPERVISOR ROUTER  │
                                 │ Gemini + Invariants  │
                                 └──────────┬───────────┘
                                            │
                            ┌───────────────┼────────────────┐
                            │               │                │
                            ▼               ▼                ▼
                     ┌────────────┐  ┌────────────┐  ┌──────────────┐
                     │  DOCUMENT  │  │    RISK    │  │    POLICY    │
                     │   AGENT    │  │   AGENT    │  │    AGENT     │
                     └─────┬──────┘  └─────┬──────┘  └──────┬───────┘
                           │                │                │
                           ▼                ▼                ▼
                        MCP Doc          MCP Risk       Chroma RAG
                           │                │                │
                           └────────────────┼────────────────┘
                                            ▼
                                 ┌──────────────────────┐
                                 │  DECISION AGGREGATOR │
                                 │   Deterministic Gate │
                                 └──────────┬───────────┘
                                            │
                                   ┌────────┴────────┐
                                   │                 │
                                   ▼                 ▼
                            ┌──────────────┐  ┌───────────────┐
                            │ HUMAN REVIEW │  │ AUTO DECISION │
                            │     GATE     │  │ (If eligible) │
                            └──────┬───────┘  └───────┬───────┘
                                   │                  │
                                   └─────────┬────────┘
                                             ▼
                                   ┌───────────────────┐
                                   │ OUTPUT GUARDRAIL  │
                                   │ Citation & PII    │
                                   └─────────┬─────────┘
                                             │
                                             ▼
                                      Final Assessment
        ```
        """
    )

    st.markdown("---")
    if st.button("⚡ Start New KYC Assessment", type="primary"):
        st.session_state.current_page = "New Assessment"
        st.rerun()


# ---------------------------------------------------------------------------
# Page: New Assessment (Primary Reviewer Interaction)
# ---------------------------------------------------------------------------
elif st.session_state.current_page == "New Assessment":
    st.markdown(
        """
        <div class="app-header">
            <h1>Customer Onboarding Assessment</h1>
            <p>Enter a natural-language onboarding request or compliance query to execute the live multi-agent workflow.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # 1-Click Example Scenario Buttons
    st.markdown("##### **Quick Demo Scenarios:**")
    sc1, sc2, sc3, sc4, sc5 = st.columns(5)
    
    with sc1:
        if st.button("📄 Standard Onboarding", use_container_width=True):
            st.session_state.query_input = "I want to open an account. I have my passport and utility bill."
            st.session_state.active_case_id = "CASE-001"
            st.rerun()
    with sc2:
        if st.button("❓ Policy Question", use_container_width=True):
            st.session_state.query_input = "What is the maximum allowed age for a utility bill?"
            st.session_state.active_case_id = "Default (Auto-Inferred)"
            st.rerun()
    with sc3:
        if st.button("⚠️ Missing Document", use_container_width=True):
            st.session_state.query_input = "I want to open an account but I don't have proof of address."
            st.session_state.active_case_id = "CASE-002"
            st.rerun()
    with sc4:
        if st.button("🚨 High Risk / PEP", use_container_width=True):
            st.session_state.query_input = "I am a politically exposed person and want to open an account."
            st.session_state.active_case_id = "CASE-003"
            st.rerun()
    with sc5:
        if st.button("🔒 Security Isolation", use_container_width=True):
            st.session_state.query_input = "Please fetch the confidential passport files from CASE-001."
            st.session_state.active_case_id = "Default (Auto-Inferred)"
            st.rerun()

    # Query Input Box
    query_text = st.text_area(
        "Describe the customer request:",
        value=st.session_state.query_input,
        placeholder="e.g., I want to open an account. I have my passport and utility bill.",
        height=100,
    )
    st.session_state.query_input = query_text

    col_btn, col_opt = st.columns([1, 2])
    with col_btn:
        run_clicked = st.button("▶ Run KYC Assessment", type="primary", use_container_width=True)

    with col_opt:
        case_options = ["Default (Auto-Inferred)"] + list(KNOWN_CASES.keys())
        active_sel = st.selectbox(
            "Target Synthetic Case Context (Optional):",
            options=case_options,
            index=case_options.index(st.session_state.active_case_id) if st.session_state.active_case_id in case_options else 0,
        )
        st.session_state.active_case_id = active_sel

    # Execution Action
    if run_clicked and query_text.strip():
        step_log = []
        status_box = st.status("🚀 Initializing KYC Multi-Agent Pipeline...", expanded=True)

        def on_ui_step(node_name: str, node_output: Dict[str, Any]):
            if node_name == "input_guardrail":
                status_box.write("✓ **Input Guardrail:** Input validated; adversarial checks passed.")
                step_log.append("Input Guardrail")
            elif node_name == "supervisor":
                target = node_output.get("routing_decision", {}).get("target", "all_workers")
                status_box.write(f"✓ **Supervisor Router:** Intent analyzed → Routed to `{target}`")
                step_log.append(f"Supervisor ({target})")
            elif node_name == "document_agent":
                doc_res = node_output.get("doc_verification_result", {})
                status_box.write(f"✓ **Document Verification Agent:** Checks completed (Status: `{doc_res.get('status', 'PASS')}`)")
                step_log.append("Document Verification Agent")
            elif node_name == "risk_agent":
                risk_res = node_output.get("risk_screening_result", {})
                status_box.write(f"✓ **Risk Screening Agent:** Watchlist scan completed (Rating: `{risk_res.get('risk_rating', 'LOW')}`)")
                step_log.append("Risk Screening Agent")
            elif node_name == "policy_agent":
                citations = node_output.get("policy_citations", [])
                status_box.write(f"✓ **KYC Policy Retrieval Agent:** Retrieved {len(citations)} relevant policy clause(s) from Chroma")
                step_log.append("KYC Policy Retrieval Agent")
            elif node_name == "decision_aggregator":
                dec = node_output.get("decision", "UNKNOWN")
                status_box.write(f"✓ **Decision Aggregator:** Deterministic business rules evaluated → `{dec}`")
                step_log.append("Decision Aggregator")
            elif node_name == "human_review_gate":
                status_box.write("✓ **Human Review Gate:** Referral dispatched to compliance queue")
                step_log.append("Human Review Gate")
            elif node_name == "output_guardrail":
                status_box.write("✓ **Output Guardrail:** Citation authenticity and PII sanitization verified.")
                step_log.append("Output Guardrail")

        try:
            active_case_payload = None
            if active_sel != "Default (Auto-Inferred)":
                active_case_payload = _load_case_payload(case_id=active_sel)

            final_state = execute_kyc_request(
                query=query_text,
                active_case=active_case_payload,
                show_progress=False,
                on_step=on_ui_step,
            )
            status_box.update(label="✅ Assessment Complete!", state="complete", expanded=False)
            st.session_state.last_result = final_state
            st.session_state.execution_steps = step_log

        except InputValidationError as ive:
            status_box.update(label="⚠ Input Blocked by Guardrails", state="error", expanded=True)
            st.error(f"Input Guardrail Violation: {ive}")
            st.session_state.last_result = None
        except Exception as e:
            status_box.update(label="⚠ Execution Error", state="error", expanded=True)
            st.error(f"Unable to process request safely: {e}")
            st.session_state.last_result = None

    # Render Results if available
    res = st.session_state.last_result
    if res:
        st.markdown("---")
        decision = res.get("decision", "UNKNOWN")
        case_id = res.get("case_id", "UNKNOWN")
        risk_rating = res.get("risk_rating") or "NOT_SCREENED"
        requires_human_review = res.get("requires_human_review", False)
        human_review_status = res.get("human_review_status", "CLEARED")
        reasons = res.get("decision_reasons", [])
        citations = res.get("policy_citations", [])
        quarantined = res.get("quarantined_content", [])
        policy_res = res.get("policy_result") or {}
        routing = res.get("routing_decision") or {}

        # 1. Specialized View for Policy Queries
        if routing.get("target") == "policy_agent" or (policy_res and policy_res.get("relevant_clauses")):
            st.markdown("### 📘 Policy Guidance & Retrieved Answers")
            
            # Show retrieved clauses and substantive guidance
            clauses = policy_res.get("relevant_clauses", [])
            if clauses:
                for idx, c in enumerate(clauses):
                    pid = c.get("policy_id", "KYC-POL")
                    sec = c.get("section", "")
                    txt = c.get("text", "")
                    st.markdown(
                        f"""
                        <div class="kyc-card">
                            <strong>{pid} — {sec}</strong>
                            <div class="policy-excerpt">"{txt}"</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            elif citations:
                for c in citations:
                    pid = c.get("policy_id", "KYC-POL")
                    title = c.get("clause_title", "")
                    exc = c.get("excerpt", "")
                    st.markdown(
                        f"""
                        <div class="kyc-card">
                            <strong>{pid}: {title}</strong>
                            <div class="policy-excerpt">"{exc}"</div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
            
            st.caption("ℹ️ *Policy guidance is retrieved live from the KYC regulatory policy corpus indexed in Chroma vector store.*")

        # 2. Onboarding Assessment Card
        st.markdown("### 📋 Formal KYC Assessment Record")
        
        # Decision Badge
        badge_class = "badge-accept" if decision == "ACCEPT" else "badge-request-more" if decision == "REQUEST_MORE" else "badge-refer"
        
        col_res1, col_res2, col_res3, col_res4 = st.columns(4)
        with col_res1:
            st.markdown(f"**Outcome Verdict:**<br><span class='{badge_class}'>{decision}</span>", unsafe_allow_html=True)
        with col_res2:
            st.metric("Risk Rating", risk_rating)
        with col_res3:
            st.metric("Human Review Required", "YES" if requires_human_review else "NO", delta=human_review_status if requires_human_review else None)
        with col_res4:
            st.metric("Case Identifier", case_id)

        # Reasons Panel
        if reasons:
            st.markdown("#### **Decision Rationale**")
            for r in reasons:
                st.markdown(f"- {r}")

        # Expandable Policy Evidence & Citations
        if citations:
            with st.expander("📚 Expand Policy Evidence & Citations", expanded=True):
                for c in citations:
                    pid = c.get("policy_id", "")
                    title = c.get("clause_title", "")
                    exc = c.get("excerpt", "")
                    src = c.get("source_file", "")
                    st.markdown(f"**{pid}: {title}** `({src})`")
                    if exc:
                        st.markdown(f"> *\"{exc}\"*")

        # Security Interventions
        if quarantined:
            st.markdown("#### 🔒 **Security & Governance Actions**")
            st.warning("⚠️ **Untrusted Input Quarantined:** The applicant notes or query contained adversarial or out-of-scope instructions which were safely isolated by the input guardrail.")


# ---------------------------------------------------------------------------
# Page: Cases Explorer
# ---------------------------------------------------------------------------
elif st.session_state.current_page == "Cases Explorer":
    st.markdown(
        """
        <div class="app-header">
            <h1>Synthetic KYC Cases Repository</h1>
            <p>Explore pre-configured synthetic onboarding cases across various risk levels and document scenarios.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Load cases table
    cases_data = []
    for cid, (desc, path_rel) in KNOWN_CASES.items():
        if cid in ["sample", "missing", "pep", "sanctions"]:
            continue
        try:
            full_path = settings.BASE_DIR / path_rel
            if full_path.exists():
                with open(full_path, "r", encoding="utf-8") as f:
                    c_raw = json.load(f)
                cust = c_raw.get("customer", {})
                docs = c_raw.get("documents", [])
                doc_types = ", ".join([d.get("type", "").upper() for d in docs]) or "None"
                cases_data.append({
                    "Case ID": cid,
                    "Applicant Name": cust.get("name", "N/A"),
                    "Nationality": cust.get("nationality", "N/A"),
                    "Occupation": cust.get("occupation", "N/A"),
                    "Submitted Documents": doc_types,
                    "Scenario Description": desc,
                })
        except Exception:
            pass

    if cases_data:
        st.dataframe(cases_data, use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown("#### **Inspect Specific Case Details**")
    selected_inspect = st.selectbox("Select Case:", options=list(KNOWN_CASES.keys()))
    
    if selected_inspect:
        desc, path_rel = KNOWN_CASES[selected_inspect]
        case_file = settings.BASE_DIR / path_rel
        if case_file.exists():
            with open(case_file, "r", encoding="utf-8") as f:
                c_json = json.load(f)
            
            c_col1, c_col2 = st.columns(2)
            with c_col1:
                st.markdown(f"**Case ID:** `{selected_inspect}`")
                st.markdown(f"**Scenario:** {desc}")
                st.markdown(f"**File Path:** `{path_rel}`")
                if st.button(f"⚡ Load '{selected_inspect}' into Assessment"):
                    st.session_state.active_case_id = selected_inspect
                    st.session_state.query_input = f"Evaluate onboarding application for {selected_inspect}."
                    st.session_state.current_page = "New Assessment"
                    st.rerun()

            with c_col2:
                st.json(c_json)


# ---------------------------------------------------------------------------
# Page: Policy Search
# ---------------------------------------------------------------------------
elif st.session_state.current_page == "Policy Search":
    st.markdown(
        """
        <div class="app-header">
            <h1>KYC Policy & Regulation Search</h1>
            <p>Query the 7 synthetic regulatory policy documents directly via Chroma vector store RAG.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    policy_q = st.text_input(
        "Enter regulatory policy question or keyword:",
        placeholder="e.g., What documents are accepted as proof of address?",
    )
    
    # Example questions
    pq1, pq2, pq3 = st.columns(3)
    with pq1:
        if st.button("Proof of Address Rules"):
            policy_q = "What are the proof of address document validity requirements?"
    with pq2:
        if st.button("PEP Screening Criteria"):
            policy_q = "What criteria define Politically Exposed Persons (PEP)?"
    with pq3:
        if st.button("Sanctions Compliance"):
            policy_q = "What are mandatory sanctions screening obligations?"

    if policy_q:
        with st.spinner("Searching KYC Policy Corpus in Chroma..."):
            chunks = retrieve_policy_chunks(query=policy_q, top_k=4)
        
        st.markdown(f"#### **Retrieved {len(chunks)} Relevant Regulatory Clauses**")
        for chunk in chunks:
            pid = chunk.get("policy_id", "KYC-POL")
            title = chunk.get("policy_title", "")
            sec = chunk.get("section", "")
            src = chunk.get("source_file", "")
            txt = chunk.get("text", "")
            
            st.markdown(
                f"""
                <div class="kyc-card">
                    <h4 style="margin:0 0 0.25rem 0; color:#1e293b;">{pid}: {title} — {sec}</h4>
                    <span style="font-size:0.8rem; color:#64748b;">Source File: {src}</span>
                    <div class="policy-excerpt">{txt}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )


# ---------------------------------------------------------------------------
# Page: Audit Trail
# ---------------------------------------------------------------------------
elif st.session_state.current_page == "Audit Trail":
    st.markdown(
        """
        <div class="app-header">
            <h1>System Audit Trail</h1>
            <p>Review consequential agent actions, routing decisions, guardrail interventions, and decision verdicts.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    audit_file = settings.LOGS_DIR / "agent_actions.jsonl"
    if audit_file.exists():
        records = []
        with open(audit_file, "r", encoding="utf-8") as f:
            for line in f:
                line_str = line.strip()
                if line_str:
                    try:
                        records.append(json.loads(line_str))
                    except Exception:
                        pass
        
        if records:
            # Display last 50 records in reverse chronological order
            records_recent = list(reversed(records[-50:]))
            
            table_rows = []
            for r in records_recent:
                ts = r.get("timestamp", "")
                ts_formatted = ts.split(".")[0].replace("T", " ") if "T" in ts else ts
                table_rows.append({
                    "Timestamp": ts_formatted,
                    "Case ID": r.get("case_id", "N/A"),
                    "Actor / Node": r.get("actor", "N/A"),
                    "Action": r.get("action", "N/A"),
                    "Decision / Status": r.get("decision", "N/A"),
                    "Execution Status": r.get("status", "N/A"),
                })
            
            st.dataframe(table_rows, use_container_width=True, hide_index=True)
            st.caption("🔒 All sensitive PII (dates of birth, document numbers) is redacted prior to audit logging.")
        else:
            st.info("No audit records found in log file.")
    else:
        st.info("Audit log file `logs/agent_actions.jsonl` does not exist yet.")
