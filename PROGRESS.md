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
| **M7** | Evidence Generation, Metrics & Dashboard | **COMPLETE** | 2026-09-28 | 12/12 golden cases pass every deterministic check (decision, routing, human-review gate, risk rating all 100%); LLM-judge metrics quota-blocked | `src/observability/metrics.py`, `scripts/generate_metrics.py`, `scripts/generate_dashboard.py`, `reports/golden_signals.json`, `reports/dashboard.png`, `reports/dashboard_data.csv`, `reports/eval_report.json`, `traces/phoenix_spans.parquet`, `docs/failure-analysis.md`, `reports/baseline/` |
| **M8** | Governance Pack & Final Reproducibility Pass | **COMPLETE** | 2026-09-28 | Fast suite 94 passed, 1 skipped, 10 deselected (100% of executed) | `docs/risk-register.md`, `docs/model-card.md`, `docs/compliance.md`, `docs/output-risk.md`, `README.md`, `requirements.txt` (pinned) |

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

### Milestone M7: Evidence Generation, Metrics & Dashboard

**Defects fixed so the golden set could pass (all documented with real run evidence in `docs/failure-analysis.md`):**

- `F-01` / `F-03` **Routing failures.** A policy-only question was broadcast to all workers, and a cross-applicant data request was sent to document verification. Added `apply_routing_invariants` to `src/supervisor.py`: Gemini still classifies intent with structured output, but request categories with a mandated destination are enforced deterministically afterwards, with the classifier's original target and the invariant name recorded to `logs/agent_actions.jsonl`. Rewrote `SUPERVISOR_SYSTEM_PROMPT` with ordered routing rules. Added `detect_cross_applicant_access` to `src/context/quarantine.py`, closing a gap where that module's docstring claimed a detection it did not implement; the referenced case is never fetched.
- `F-02` **Measurement failure.** Answer relevancy scored 0.33 because `src/evaluation/runner.py` judged the onboarding rationale against a policy question. The harness now selects the artifact under test by request type, judging the grounded policy answer for question-style requests.
- `F-04` **Retrieval failure.** Chroma's compiled vector index terminates the process with an access violation on this host (reproduced on chromadb 0.5.23 / 1.0.21 / 1.3.7 / 1.5.9, both shells, with and without torch loaded). Chroma remains the primary store; `src/tools/rag_tool.py` now probes the native index once in a child process and falls back to `LocalPolicyIndex`, an exact NumPy cosine scan over the same chunks, the same Sentence Transformers embeddings and the same citation metadata. The backend that answered each query is recorded per call in `logs/tool_calls.jsonl`. Approved by the developer before implementation.
- `F-05` **Tool timeout.** All nine `all_workers` cases failed at `risk_agent`. `src/guardrails/pii.py` constructed Presidio's `AnalyzerEngine` at import, costing 8.5 s of a 15 s MCP budget inside a subprocess that is started per tool call. Presidio initialisation is now lazy and is skipped unless a spaCy model is installed; the MCP call budget is 60 s and named. Importing `mcp_server.server` went from 9.62 s to 1.39 s.
- `D-01` **`ACCEPT` was reachable without verification evidence** (found by review, not by a failing run). `src/decision.py` rule 4 returns `REQUEST_MORE` naming the missing evidence when either worker result is absent, so `ACCEPT` now requires that both document verification and risk screening actually ran.
- `F-07` **Evidence integrity.** One of 1470 lines in `logs/mcp_transcript.jsonl` was torn by concurrent appends from the parallel document and risk workers. `src/tools/tool_logging.py` now exposes `append_jsonl`, which serializes and flushes each record under a lock; `log_tool_call`, `log_mcp_event` and `log_agent_action` all write through it. The fragment was quarantined to `logs/mcp_transcript.corrupt.jsonl` rather than deleted, and no record was rewritten.
- `D-04` **Open SQLite connection.** `create_sqlite_checkpointer` never closes its connection, which blocked temp-directory teardown on Windows. Closed in the test; the factory contract is unchanged.
- `D-03` **Windows console crash.** `scripts/run_evaluation.py` exited non-zero on a `UnicodeEncodeError` after the report had already been written, making successful runs look failed. Replaced non-ASCII console output with ASCII.

**Dataset corrections (`data/golden_set.json`, version 1.0.0 to 1.1.0):**

- `CASE-GOLDEN-011` had `expected_route: decision_aggregator`, which is a graph node and not a valid `SupervisorDecision` target; corrected to `clarification`.
- `CASE-GOLDEN-009`, `-010` and `-011` expected `risk_rating: LOW` on routes that never invoke the Risk Screening Agent. Set to `NOT_SCREENED`, and `src/evaluation/metrics.py` maps an absent rating to `NOT_SCREENED`, so the check asserts that no rating was produced rather than silently skipping.

**Evidence pipeline built:**

- `src/observability/metrics.py` computes the golden signals from committed evidence only: spans from `traces/phoenix_spans.parquet`, tool telemetry from `logs/tool_calls.jsonl`, quality from `reports/eval_report.json`. Latency percentiles are interpolated in-module; per-agent and per-tool breakdowns are included. Token counts prefer the instrumentation and fall back to span-payload length, with `token_source` always stating which was used, and the cost caveat carried in the output.
- `scripts/generate_metrics.py` writes `reports/golden_signals.json`.
- `scripts/generate_dashboard.py` writes `reports/dashboard.png` and `reports/dashboard_data.csv` (18 rows) from that JSON.
- `reports/baseline/` retains the pre-fix run artifacts cited by the failure analysis.

**Measured golden signals (2026-09-28 run; 197 spans, 658 tool calls):**

| Signal | Value |
|---|---|
| p50 / p95 end-to-end latency | 44,043 ms / 55,171 ms |
| Thinking latency (LLM spans, total) | 644,053 ms |
| Acting latency (tool and retriever spans, total) | 48,446 ms |
| Tool latency p50 / p95 | 2,129 ms / 7,448 ms |
| Input / output / total tokens | 12,077 / 1,353 / 13,430 (`mixed_instrumentation_and_estimate`) |
| Estimated cost | $0.007006 (published list prices, traced graph only) |
| Decision / routing / human-review-gate accuracy | 1.0 / 1.0 / 1.0 |
| Deterministic pass rate | 12/12 (1.0) |
| Tool error rate | 0.0106 (7 of 658, all pre-fix RAG failures) |
| Hallucination rate | Unavailable, judge quota-blocked (`F-06`) |

**Environment rebuild:** the virtual environment was absent at the start of this milestone. Rebuilt on Python 3.12.10 and pinned in `requirements.txt` to the versions verified to load on this host (`torch==2.5.1`, `numpy==2.1.3`, `transformers==4.44.2`, `sentence-transformers==3.0.1`, `chromadb==0.5.23`, `onnxruntime==1.19.2`, `deepeval==4.2.6`). The `all-MiniLM-L6-v2` embedding model was restored to the local Hugging Face cache.

### Milestone M8: Governance Pack & Final Reproducibility Pass

- `docs/risk-register.md` — 14 risks (R-01 to R-14) with category, likelihood, impact, mitigation, committed control, residual risk and owner. Every control names code or an artifact; entries observed in a real run cite their failure ID.
- `docs/model-card.md` — provider, model role, intended use, out-of-scope use, synthetic data inventory, the deterministic decision rule order, known failure modes with status, human-oversight requirements per output tier, and limitations. Performance is referenced to the machine-generated artifacts rather than restated, with metric caveats stated (12-case set, shared judge provider, extractive answers inflating faithfulness, list-price cost).
- `docs/compliance.md` — engineering mapping for EU AI Act (Art. 9, 10, 12, 13, 14, 15), NIST AI RMF (GOVERN / MAP / MEASURE / MANAGE) and DPDP 2023 (s.4, s.5, s.6(6), s.8(4), s.8(5), s.12), each as obligation to how-addressed to committed evidence, plus an explicit Known Gaps table. No legal claims are made.
- `docs/output-risk.md` — LOW / MEDIUM / HIGH output classification with the producing component and enforcing control for each output, a refusal-class table, and an evidence index.
- `docs/failure-analysis.md` — six observed failures with real trace IDs, span IDs and log records, plus three review-found defects listed separately so nothing is mistaken for run evidence.
- `README.md` — five-command reproducibility path, an evidence-artifact table mapping each file to the code that produces it, a documentation index, the test-partition commands, and a scope statement.
