# Project Progress & Implementation Status

## Milestone Status Matrix

| Milestone | Description | Status | Verification Date | Test Pass Rate | Key Artifacts |
|---|---|:---:|:---:|:---:|---|
| **M0** | Project Foundations & Environment Setup | **COMPLETE** | 2026-09-27 | 100% (2/2 tests) | `.env.example`, `requirements.txt`, `pyproject.toml`, `src/config.py`, `src/cli.py` |
| **M1** | State Definition & LangGraph Agentic Core | **COMPLETE** | 2026-09-27 | 100% (18/18 tests) | `src/state.py`, `src/supervisor.py`, `src/agents/*.py`, `src/decision.py`, `src/graph.py`, `data/*.json`, `data/kyc_copilot.db` |
| **M2** | MCP Server & Agentic RAG | **COMPLETE** | 2026-09-27 | 100% (36/36 tests) | `mcp_server/`, `src/tools/mcp_client.py`, `src/tools/rag_tool.py`, `src/tools/tool_logging.py`, `logs/tool_calls.jsonl`, `logs/mcp_transcript.jsonl` |
| **M3** | Context Engineering & Multi-Tier Memory | **COMPLETE** | 2026-09-27 | 100% (46/46 tests) | `src/context/`, `src/memory/`, `logs/memory_test.log`, `tests/test_context_engineering.py`, `tests/test_memory_persistence.py` |
| **M4** | Security Controls, Guardrails & Audit Trail | **COMPLETE** | 2026-09-27 | 100% (Fast & Local Validated) | `src/guardrails/`, `src/observability/`, `logs/agent_actions.jsonl`, `tests/test_security.py` |
| **M5** | Arize Phoenix Observability & OpenTelemetry Tracing | **COMPLETE** | 2026-09-27 | Statically Verified & Fast Suite Ready | `src/observability/tracing.py`, `traces/phoenix_spans.parquet`, `scripts/generate_traces.py`, `tests/test_observability.py` |
| **M6** | Comprehensive Evaluation & DeepEval Harness | **COMPLETE** | 2026-09-27 | 100% (89/89 fast tests pass) | `data/golden_set.json`, `src/evaluation/`, `scripts/run_evaluation.py`, `tests/test_loops.py`, `tests/test_tool_contracts.py`, `tests/test_key_pool.py` |
| **M7** | Evidence Generation, Metrics & Dashboard | *PENDING* | — | — | — |
| **M8** | Governance Pack & Final Reproducibility Pass | *PENDING* | — | — | — |

---

## Detailed Milestone Execution Log

### Milestone M0: Project Foundations
- Established Python 3.11+ virtual environment and dependencies.
- Created configuration loader (`src/config.py`) with Pydantic settings.
- Scaffolded project structure and CLI entrypoint (`src/cli.py`).
- Validated with `tests/test_config.py`.

### Milestone M1: LangGraph Agentic Core
- Defined typed graph state `OnboardingState` and structured Pydantic models in `src/state.py`.
- Built structured Gemini-powered / deterministic supervisor router in `src/supervisor.py`.
- Implemented three specialist worker agents in `src/agents/` (Document Verification, Risk Screening, KYC Policy Retrieval).
- Built deterministic business rule engine and Human Review Gate in `src/decision.py`.
- Constructed compiled LangGraph `StateGraph` with parallel fan-out/fan-in and SQLite checkpointer in `src/graph.py`.
- Added synthetic test cases in `data/` (`sample_case.json`, `case_missing_docs.json`, `case_pep_risk.json`, `case_sanctions_risk.json`).
- Verified end-to-end execution through CLI and 18 unit/integration tests in `tests/`.

### Milestone M2: MCP Server & Agentic RAG
- Implemented standalone FastMCP Server (`mcp_server/server.py`, `mcp_server/tools.py`, `mcp_server/resources.py`) exposing 3 tools (`get_applicant_case`, `verify_document`, `screen_risk_lists`) and 1 resource (`kyc-policy://corpus`).
- Created unified schema normalization layer for `customer` → `applicant_data.identity` and pre-masked PII handling.
- Built Chroma + Sentence-Transformers RAG system (`src/tools/rag_tool.py`) indexing the 7 synthetic KYC policy documents with metadata citations.
- Built MCP Client adapter (`src/tools/mcp_client.py`) using `langchain-mcp-adapters` `MultiServerMCPClient` over local stdio transport.
- Implemented normalized tool telemetry (`src/tools/tool_logging.py`) logging to `logs/tool_calls.jsonl` and `logs/mcp_transcript.jsonl` with automatic PII sanitization (DOBs, document numbers, IDs).
- Updated CLI (`src/cli.py`) with `--case-id` option and automatic applicant schema normalization.
- Authored comprehensive test suites (`tests/test_mcp.py`, `tests/test_rag.py`) achieving 100% pass rate.

### Milestone M3: Context Engineering & Multi-Tier Memory
- Created Context Engineering layer (`src/context/`) with 5 core operations:
  - `writer.py`: Extracts verified structured facts (e.g. `primary_identity_verified`, `proof_of_address_verified`, `risk_screening_status`) without sensitive PII.
  - `selector.py`: Curates minimal, worker-specific context payloads (least privilege).
  - `compressor.py`: Compresses multi-turn conversation history into concise executive summaries.
  - `isolator.py`: Formats untrusted applicant-supplied data in rigid delimiter blocks (`<UNTRUSTED_APPLICANT_CONTENT>`).
  - `quarantine.py`: Detects adversarial prompt injection / policy overrides and moves them to `state["quarantined_content"]`.
- Built 3-Tier Multi-Tier Memory architecture (`src/memory/`):
  - **Tier 1 (Working Memory):** `src/memory/short_term.py` for in-flight state and delta reductions.
  - **Tier 2 (Episodic Memory):** `src/memory/episodic.py` with `langgraph-checkpoint-sqlite` for thread continuity and crash recovery.
  - **Tier 3 (Semantic Long-Term Memory):** `src/memory/long_term.py` with LangMem-compatible persistent store namespaced by `("applicants", applicant_id)`.
  - **Coordinator:** `src/memory/manager.py` coordinating across all 3 tiers.
- Validated multi-session SQLite checkpoint recovery, cross-process LangMem persistence, zero cross-applicant memory leakage, and prompt-injection quarantine.
- Generated machine-verifiable evidence artifact `logs/memory_test.log`.
- All 46 tests passing (100% pass rate).

### Milestone M4: Security Controls, Guardrails & Audit Trail
- Created centralized PII detection, redaction, and log sanitization engine (`src/guardrails/pii.py`) with support for dictionary-key redactions (`[REDACTED_DOB]`, `[REDACTED_ID]`), free-text regex masking (dates, SSNs, passports, emails, phones), and Presidio integration fallback.
- Implemented Input Guardrails (`src/guardrails/input.py`):
  - Max payload size constraint (25KB).
  - Strict Case ID syntax validation (`^[A-Za-z0-9_-]+$`) to prevent directory traversal / injection.
  - Adversarial prompt-injection scanning and quarantining on free-text applicant notes.
- Implemented Output Guardrails (`src/guardrails/output.py`):
  - **High-Risk Decision Invariant:** High-risk or risk-hit applicants (sanctions match, PEP match, or `HIGH` risk rating) cannot receive an `ACCEPT` verdict under any circumstances; overridden to `REFER` with mandatory human review.
  - Authentic policy citation verification against KYC corpus IDs (`KYC-001` through `KYC-007`).
  - Output PII leakage protection.
- Hardened FastMCP tool server (`mcp_server/tools.py`) against path traversal attacks in `get_applicant_case`.
- Implemented consequential action audit logger (`src/observability/audit.py`) writing structured, PII-sanitized audit records to `logs/agent_actions.jsonl`.
- Integrated consequential logging and guardrails across Supervisor, Document Agent, Risk Agent, Policy Agent, Decision Aggregator, Human Review Gate, and CLI (`src/cli.py`).
- Authored comprehensive security test suite (`tests/test_security.py`).

### Milestone M5: Arize Phoenix Observability & OpenTelemetry Tracing
- Installed and configured `arize-phoenix`, `openinference-instrumentation-langchain`, `pyarrow`, and `pandas`.
- Built local, in-process OpenTelemetry tracing infrastructure (`src/observability/tracing.py`):
  - Singleton `TracerProvider` with `InMemorySpanExporter` and `SimpleSpanProcessor`.
  - OpenInference auto-instrumentation for LangChain and LangGraph nodes/runnables.
  - Custom span creation (`start_custom_span`) with strict PII sanitization for MCP client calls (`call_mcp_tool`, `call_mcp_resource`) and Chroma RAG policy queries (`retrieve_policy_chunks`).
  - Structured trace export (`export_trace_spans_to_parquet`) generating `traces/phoenix_spans.parquet` with hex IDs (`trace_id`, `span_id`, `parent_id`), durations, status codes, and redacted attributes.
- Created trace generation and reproducibility script (`scripts/generate_traces.py`) running canonical test cases (`CASE-SYNTH-001` through `CASE-SYNTH-004`).
- Updated `pyproject.toml` with `addopts = "-p no:phoenix"` to ensure clean pytest execution.
- Authored test suite (`tests/test_observability.py`) covering tracer initialization, custom spans, tool spans, and Parquet schema integrity.

### Milestone M6: Comprehensive Evaluation & DeepEval Harness
- Created canonical synthetic evaluation dataset (`data/golden_set.json`) containing exactly 12 structured test cases covering all architectural paths (Accept, Missing Docs, Expired ID, PEP, Sanctions, High Risk, Adverse Media, Prompt Injection, Cross-Applicant, Policy FAQ, Ambiguous Query, Returning Memory).
- Installed and configured `deepeval` (v4.2.6) adhering to the strict Google Gemini-only provider constraint.
- Implemented `GeminiKeyPool` (`src/evaluation/key_pool.py`) providing deterministic round-robin rotation across `1..N` configured Gemini keys (`GEMINI_API_KEY_1` .. `GEMINI_API_KEY_N`), quota-exhaustion detection (`429`, `RESOURCE_EXHAUSTED`), and safe credential telemetry.
- Implemented `GeminiJudge` (`src/evaluation/gemini_judge.py`) subclassing `DeepEvalBaseLLM` with key pool rotation and graceful quota recovery.
- Built DeepEval metrics factory (`src/evaluation/metrics.py`) configuring `FaithfulnessMetric`, `AnswerRelevancyMetric`, and `HallucinationMetric` bound to `GeminiJudge`, alongside deterministic decision/routing evaluators.
- Built evaluation harness runner (`src/evaluation/runner.py`) and CLI script (`scripts/run_evaluation.py`) with support for checkpointing (`reports/eval_checkpoint.json`), single-case runs (`--case`), pending-only resumption (`--only-pending`), deterministic-only execution (`--deterministic-only`), and machine-readable export (`reports/eval_report.json`).
- Authored comprehensive test suites:
  - `tests/test_key_pool.py`: Single/multi-key deterministic rotation, quota handling, exhaustion fallback, checkpoint serialization, secret hygiene.
  - `tests/test_loops.py`: Runaway loop prevention, recursion limits, step boundaries, safe termination.
  - `tests/test_tool_contracts.py`: Input/output schema validation and error paths for MCP tools and Chroma RAG retriever.
  - `tests/test_routing.py`: Expanded supervisor routing edge cases.
- All 89 fast tests passing (100% pass rate).


