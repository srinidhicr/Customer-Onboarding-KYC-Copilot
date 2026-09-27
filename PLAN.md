# Customer Onboarding & KYC Copilot — Implementation Plan

This plan is based on `ARCHITECTURE.md` and adheres to the development rules and constraints defined in `AGENTS.md`.

---

## 1. Plan Overview

The project is structured into 9 incremental milestones (M0 to M8).
Each milestone has an isolated scope, acceptance criteria, verification commands, and human approval gates.

**Development Rules:**
- Google Gemini is the only LLM provider.
- All onboarding data is synthetic.
- Every claim and score must be backed by machine-generated evidence.
- No git commits or alterations to git history by agent.
- Explicit pause after each milestone for human review.

---

## 2. Milestones

### Milestone M0: Project Foundations & Environment Setup
- **Objective:** Set up project structure, dependency management, configuration loading, git hygiene, and a minimal CLI entry point.
- **Components to create:**
  - `requirements.txt`
  - `.env.example`
  - `.gitignore`
  - `README.md`
  - `src/__init__.py`
  - `src/config.py`
  - `src/cli.py`
- **Dependencies:** Python 3.11+, `python-dotenv`, `pydantic`, `pydantic-settings`, `typer` (or standard CLI library)
- **Acceptance Criteria:**
  - Standard directory layout created matching `ARCHITECTURE.md`.
  - Config module properly loads environment variables with validation.
  - CLI prints basic help and version info.
  - `.gitignore` ensures secrets and runtime artifacts are not committed.
- **Validation Commands:**
  - `python -m src.cli --help`
  - `pytest` (or basic test script verifying config loading)
- **Evidence Artifacts:** Baseline configuration and clean repository layout.
- **Stop Point:** STOP and wait for developer authorization before M1.

---

### Milestone M1: State Definition & LangGraph Agentic Core
- **Objective:** Establish the typed state schema, supervisor intent router, stub/baseline worker agents, deterministic decision aggregator, and SQLite checkpointing.
- **Components to create:**
  - `src/state.py` (TypedDict `OnboardingState` and Pydantic validation models)
  - `src/supervisor.py` (Gemini-driven structured routing)
  - `src/agents/__init__.py`
  - `src/agents/prompts.py`
  - `src/agents/document_agent.py`
  - `src/agents/risk_agent.py`
  - `src/agents/policy_agent.py`
  - `src/decision.py` (Deterministic business rule aggregator: `ACCEPT`, `REQUEST_MORE`, `REFER`)
  - `src/graph.py` (LangGraph state graph with conditional edges & SQLite checkpointer)
  - `data/sample_case.json` (Synthetic test case)
- **Dependencies:** `langgraph`, `langgraph-checkpoint-sqlite`, `google-genai` / `langchain-google-genai`, `pydantic`
- **Acceptance Criteria:**
  - `OnboardingState` supports all required lifecycle fields, evidence slots, and quarantine structures.
  - Supervisor produces valid structured routing decisions.
  - Graph executes end-to-end on synthetic input with fan-out/fan-in to workers.
  - Decision aggregator enforces deterministic ACCEPT/REQUEST_MORE/REFER rules without LLM drift.
  - Graph state persists into SQLite checkpoint database.
- **Validation Commands:**
  - `python -m src.cli --case data/sample_case.json`
  - `pytest tests/test_routing.py`
- **Evidence Artifacts:** Working state graph execution and SQLite checkpoint.
- **Stop Point:** STOP and wait for developer authorization before M2.

---

### Milestone M2: MCP Server & Agentic RAG
- **Objective:** Implement the standalone Python MCP server with domain tools/resources and the Chroma-based policy RAG retriever.
- **Components to create:**
  - `mcp_server/__init__.py`
  - `mcp_server/server.py`
  - `mcp_server/tools.py` (`get_applicant_case`, `verify_document`, `screen_risk_lists`)
  - `mcp_server/resources.py` (`kyc-policy://corpus`)
  - `data/policy_corpus/*.md` (Synthetic KYC policy documents)
  - `data/applicants/*.json`, `data/risk_lists/*.json`
  - `src/tools/__init__.py`
  - `src/tools/rag_tool.py` (Chroma + Sentence-Transformers)
  - `src/tools/tool_logging.py` (Normalized tool invocation logging)
- **Dependencies:** `mcp`, `langchain-mcp-adapters`, `chromadb`, `sentence-transformers`
- **Acceptance Criteria:**
  - MCP server exposes 3 operational tools and 1 resource over stdio.
  - Agents invoke MCP tools via `langchain-mcp-adapters`.
  - Chroma vector store indexes policy corpus; `rag_tool` performs semantic search with clause citations.
  - Tool calls log to `logs/tool_calls.jsonl` and `logs/mcp_transcript.jsonl`.
- **Validation Commands:**
  - `pytest tests/test_tool_contracts.py`
  - `python -m src.cli --case data/sample_case.json` (inspect tool execution)
- **Evidence Artifacts:** `logs/tool_calls.jsonl`, `logs/mcp_transcript.jsonl`.
- **Stop Point:** STOP and wait for developer authorization before M3.

---

### Milestone M3: Context Engineering & Multi-Tier Memory
- **Objective:** Implement context management operations (write, select, compress, isolate, quarantine) and 3-tier memory (working, episodic SQLite, semantic LangMem).
- **Components to create:**
  - `src/context/__init__.py`
  - `src/context/writer.py`
  - `src/context/selector.py`
  - `src/context/compressor.py`
  - `src/context/isolator.py`
  - `src/context/quarantine.py`
  - `src/memory/__init__.py`
  - `src/memory/short_term.py`
  - `src/memory/long_term.py` (LangMem integration)
  - `src/memory/manager.py`
  - `tests/test_memory_persistence.py`
- **Dependencies:** `langmem`, `sqlite3`
- **Acceptance Criteria:**
  - Context selector curates worker-specific prompt payloads.
  - Compressor summarizes older conversational turns.
  - Untrusted input is quarantined and marked as data, never instructions.
  - Semantic memory persists durable facts across separate sessions/processes.
- **Validation Commands:**
  - `pytest tests/test_memory_persistence.py`
- **Evidence Artifacts:** `logs/memory_test.log`, populated SQLite/LangMem stores.
- **Stop Point:** STOP and wait for developer authorization before M4.

---

### Milestone M4: Security Controls, Guardrails & Audit Trail
- **Objective:** Build input and output guardrails, PII redaction/masking with Presidio, prompt injection defense, and comprehensive audit trail logging.
- **Components to create:**
  - `src/guardrails/__init__.py`
  - `src/guardrails/input.py` (Prompt injection, cross-applicant protection)
  - `src/guardrails/output.py` (Sensitive data leakage check)
  - `src/guardrails/pii.py` (Presidio anonymization & masking)
  - `src/observability/audit.py` (Consequential action logger)
- **Dependencies:** `presidio-analyzer`, `presidio-anonymizer`, `guardrails-ai` or `llm-guard`
- **Acceptance Criteria:**
  - Untrusted prompts attempting injection or policy overrides are intercepted and quarantined.
  - PII (national IDs, DOBs) are masked in all logs (`[REDACTED]`).
  - Consequential actions (routing, decisions, escalations) log to `logs/agent_actions.jsonl`.
- **Validation Commands:**
  - `pytest tests/test_security.py` (including injection and PII sanitization tests)
- **Evidence Artifacts:** `logs/agent_actions.jsonl` (sanitized).
- **Stop Point:** STOP and wait for developer authorization before M5.

---

### Milestone M5: Arize Phoenix Observability & OpenTelemetry Tracing
- **Objective:** Instrument all agent invocations, LLM spans, and tool calls with Phoenix / OpenTelemetry / OpenInference.
- **Components to create:**
  - `src/observability/__init__.py`
  - `src/observability/tracing.py` (Phoenix initialization & span collectors)
  - `scripts/generate_traces.py` (Trace generator and exporter)
- **Dependencies:** `arize-phoenix`, `opentelemetry-sdk`, `openinference-instrumentation-langchain`, `openinference-instrumentation-google-genai`
- **Acceptance Criteria:**
  - Real end-to-end runs produce full multi-agent traces with latency and token breakdowns.
  - Traces export cleanly to `traces/phoenix_spans.parquet` (or jsonl).
  - No synthetic trace IDs or span IDs are fabricated.
- **Validation Commands:**
  - `python scripts/generate_traces.py`
  - `ls -lh traces/phoenix_spans.parquet`
- **Evidence Artifacts:** `traces/phoenix_spans.parquet`.
- **Stop Point:** STOP and wait for developer authorization before M6.

---

### Milestone M6: Comprehensive Evaluation & DeepEval Harness
- **Objective:** Build golden dataset (10–15 cases), DeepEval evaluation harness, and pytest suites for routing, loop termination, and tool contracts.
- **Components to create:**
  - `data/golden_set.json`
  - `scripts/run_evaluation.py` (DeepEval test runner with Gemini judge)
  - `tests/test_routing.py`
  - `tests/test_loops.py`
  - `tests/test_tool_contracts.py`
- **Dependencies:** `deepeval`, `pytest`
- **Acceptance Criteria:**
  - Golden set covers all critical decision paths (`ACCEPT`, `REQUEST_MORE`, `REFER`, `REFUSE`).
  - DeepEval measures faithfulness, hallucination, and answer relevance using Gemini.
  - Loop guard test validates that recursion/step limit terminates runaway execution.
  - All test suites pass.
- **Validation Commands:**
  - `pytest tests/`
  - `python scripts/run_evaluation.py`
- **Evidence Artifacts:** `reports/eval_report.json`.
- **Stop Point:** STOP and wait for developer authorization before M7.

---

### Milestone M7: Evidence Generation, Metrics & Dashboard
- **Objective:** Generate machine-calculated golden signals, failure analysis with root causes, and visual dashboard artifacts.
- **Components to create:**
  - `scripts/generate_metrics.py`
  - `scripts/generate_dashboard.py`
  - `docs/failure-analysis.md` (3 real failure cases documented with span IDs)
- **Dependencies:** `pandas`, `matplotlib`, `pyarrow`
- **Acceptance Criteria:**
  - Golden signals report computes p50/p95 latencies, token consumption, estimated cost, and accuracy from real trace logs.
  - Dashboard script generates visual chart `reports/dashboard.png` and raw data `reports/dashboard_data.csv`.
  - Failure analysis cites verifiable run IDs and span IDs from actual runs.
- **Validation Commands:**
  - `python scripts/generate_metrics.py`
  - `python scripts/generate_dashboard.py`
- **Evidence Artifacts:** `reports/golden_signals.json`, `reports/dashboard.png`, `reports/dashboard_data.csv`, `docs/failure-analysis.md`.
- **Stop Point:** STOP and wait for developer authorization before M8.

---

### Milestone M8: Governance Pack & Final Reproducibility Pass
- **Objective:** Finalize regulatory and safety documentation (risk register, model card, compliance mapping, output risk) citing committed code and verify one-command reproduction.
- **Components to create:**
  - `docs/risk-register.md`
  - `docs/model-card.md`
  - `docs/compliance.md`
  - `docs/output-risk.md`
  - `README.md` (Final reproduction guide and architecture narrative)
- **Dependencies:** None (documentation & validation scripts)
- **Acceptance Criteria:**
  - Every governance claim cites an existing, committed code file or machine-generated artifact.
  - README provides clear commands to run the application, regenerate traces, run evaluation, and view metrics.
  - Full end-to-end clean run test succeeds without errors or missing files.
- **Validation Commands:**
  - Fresh execution of demo command: `python -m src.cli --case data/sample_case.json`
- **Evidence Artifacts:** Complete governance pack in `docs/`.
- **Stop Point:** Final project delivery review.

---

## 3. Dependency Graph Between Milestones

```
M0 (Foundation & Environment)
  │
  ▼
M1 (LangGraph Core & State)
  │
  ▼
M2 (MCP Server & Policy RAG)
  │
  ▼
M3 (Context Engineering & Memory)
  │
  ▼
M4 (Security, Guardrails & Audit)
  │
  ▼
M5 (Phoenix Observability & Tracing)
  │
  ▼
M6 (DeepEval & Test Suites)
  │
  ▼
M7 (Evidence Generation & Dashboard)
  │
  ▼
M8 (Governance Pack & Final Documentation)
```
