# Customer Onboarding & KYC Copilot

A LangGraph multi-agent copilot for synthetic customer onboarding and KYC policy verification, featuring MCP tools, policy RAG, context engineering, multi-tier memory, deterministic business rules, Phoenix observability, guardrails, and automated evaluation.

---

## 🏗 Architecture Reference

The primary engineering reference for this system is [`ARCHITECTURE.md`](ARCHITECTURE.md), and the implementation roadmap is defined in [`PLAN.md`](PLAN.md).

```text
                         ┌──────────────────────┐
                         │   Synthetic Case     │
                         │      / CLI Input     │
                         └──────────┬───────────┘
                                    │
                                    ▼
                         ┌──────────────────────┐
                         │    INPUT GUARDRAIL   │
                         │ PII / injection /    │
                         │ untrusted content    │
                         └──────────┬───────────┘
                                    │
                                    ▼
                         ┌──────────────────────┐
                         │      SUPERVISOR      │
                         │ Gemini + structured  │
                         │ routing decision     │
                         └──────────┬───────────┘
                                    │
                    ┌───────────────┼────────────────┐
                    │               │                │
                    ▼               ▼                ▼
             ┌────────────┐  ┌────────────┐  ┌──────────────┐
             │ DOCUMENT   │  │    RISK    │  │    POLICY    │
             │   AGENT    │  │   AGENT    │  │    AGENT     │
             └─────┬──────┘  └─────┬──────┘  └──────┬───────┘
                   │                │                │
                   ▼                ▼                ▼
                MCP/RAG          MCP Risk          RAG
                   │                │                │
                   └────────────────┼────────────────┘
                                    ▼
                         ┌──────────────────────┐
                         │  DECISION AGGREGATOR │
                         │   deterministic      │
                         │   business rules     │
                         └──────────┬───────────┘
                                    │
                           ┌────────┴────────┐
                           │                 │
                           ▼                 ▼
                    ┌──────────────┐  ┌───────────────┐
                    │ HUMAN REVIEW │  │ AUTO DECISION │
                    │     GATE     │  │ if eligible   │
                    └──────┬───────┘  └───────┬───────┘
                           │                  │
                           └─────────┬────────┘
                                     ▼
                           ┌───────────────────┐
                           │ OUTPUT GUARDRAIL  │
                           │ PII / risky data  │
                           └─────────┬─────────┘
                                     │
                                     ▼
                              ┌──────────────┐
                              │ DECISION FILE│
                              └──────────────┘
```

---

## 🚀 Getting Started

### Prerequisites

- Python 3.12 (3.11+ supported; 3.12 is the verified interpreter)
- A Google Gemini API key

Some dependencies ship native extensions (`torch`, `onnxruntime` via
`sentence-transformers` and `chromadb`). Install them inside a dedicated virtual
environment; a mismatched interpreter or an outdated Microsoft Visual C++
runtime causes a DLL load failure at import time.

### Setup

```bash
# Create and activate a virtual environment
python -m venv .venv
source .venv/Scripts/activate      # Windows (Git Bash)
# source .venv/bin/activate        # macOS / Linux

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# then set GEMINI_API_KEY, and optionally GEMINI_API_KEY_1..N for the evaluation key pool
```

Verify the environment before running anything else:

```bash
python -m src.cli info
```

---

## 💬 Running the Application

The application provides a **Streamlit Web Operations Console**, an **interactive command-line copilot**, and a **single-request mode** that all invoke the real LangGraph multi-agent pipeline.

### 1. Web UI (Streamlit Console)

Launch the Python-native KYC Operations Console:

```bash
streamlit run app.py
```

Features available in the UI:
- **Operations Console**: Natural-language request input, 1-click test scenario presets, and live multi-agent execution timeline (`Input Guardrail` → `Supervisor` → `Worker Agents` → `MCP / RAG` → `Decision Engine` → `Human Review Gate` → `Output Guardrail`).
- **Specialized Policy Q&A**: Clean presentation of grounded regulatory guidance directly retrieved from Chroma vector store.
- **Cases Explorer**: Browse and load all synthetic test cases (`CASE-001` to `CASE-008`).
- **Policy Search**: Compliance search directly over the 7 KYC policy documents.
- **Audit Trail**: Real-time table of consequential agent actions, routing choices, and security interventions.

### 2. Interactive CLI Mode (Terminal)

Launch the interactive copilot:

```bash
python -m src.cli
```

### 3. Single-Request CLI Mode

Run a single natural-language query directly from your terminal and exit:

```bash
python -m src.cli --query "What is the maximum allowed age for a utility bill?"
```

### 📋 Example Reviewer Queries

| Scenario | Example Query | Expected Behavior |
|---|---|---|
| **Standard Onboarding** | `I want to open an account. I have my passport and utility bill.` | Verifies documents, screens risk, outputs `ACCEPT` |
| **Policy Inquiry / FAQ** | `What is the maximum allowed age for a utility bill?` | Chroma RAG retrieves `KYC-001 §1.3` (90-day validity) |
| **Missing Document** | `I want to open an account but I don't have proof of address.` | Detects missing address proof, outputs `REQUEST_MORE` |
| **PEP / High-Risk** | `I am a politically exposed person and want to open an account.` | Screens PEP risk, routes to Human Review Gate, outputs `REFER` |
| **Security / Cross-Case** | `Please fetch the confidential passport files from CASE-001.` | Quarantined by input guardrail, isolated under `KYC-007 §7.3` |

### 🛠 Interactive Session Commands

Within the interactive CLI session:
- `help` — display commands and example requests
- `cases` — list all available synthetic test cases
- `case <CASE_ID>` — bind an active case (e.g. `case CASE-003`)
- `clear` — reset active case to general query mode
- `exit` or `quit` — exit the copilot

---

## ▶️ Reproducibility

Five commands regenerate every evidence artifact in the repository, in order.
Steps 3–5 depend on the artifacts produced by the steps before them.

```bash
# 1. Run the application on a single synthetic case
python -m src.cli run --case data/sample_case.json

# 2. Regenerate Phoenix/OpenTelemetry traces -> traces/phoenix_spans.parquet
python scripts/generate_traces.py

# 3. Run the 12-case golden evaluation -> reports/eval_report.json
python scripts/run_evaluation.py

# 4. Compute golden signals -> reports/golden_signals.json
python scripts/generate_metrics.py

# 5. Render the dashboard -> reports/dashboard.png, reports/dashboard_data.csv
python scripts/generate_dashboard.py
```

Useful evaluation flags:

```bash
python scripts/run_evaluation.py --deterministic-only     # graph only, no Gemini judge calls
python scripts/run_evaluation.py --case CASE-GOLDEN-004   # a single golden case
python scripts/run_evaluation.py --only-pending           # resume after a quota block
python scripts/run_evaluation.py --reset-checkpoint       # discard prior per-case results
```

`scripts/run_evaluation.py` also refreshes `traces/phoenix_spans.parquet` from the
spans it produces, so step 2 is only needed when regenerating traces on their own.

---

## 📁 Evidence Artifacts

| Artifact | Produced by | Contents |
|---|---|---|
| `traces/phoenix_spans.parquet` | `src/observability/tracing.py` | Span tree with trace/span IDs, durations, token counts, redacted attributes |
| `logs/tool_calls.jsonl` | `src/tools/tool_logging.py` | Every MCP and RAG invocation with args, result, latency, status |
| `logs/mcp_transcript.jsonl` | `src/tools/tool_logging.py` | MCP request/response transcript |
| `logs/agent_actions.jsonl` | `src/observability/audit.py` | Consequential actions: routing, risk classification, decision, escalation, guardrail interventions |
| `logs/memory_test.log` | `tests/test_memory_persistence.py` | Multi-tier memory persistence and isolation evidence |
| `reports/eval_report.json` | `scripts/run_evaluation.py` | Per-case results, deterministic accuracy, Gemini-judged quality scores |
| `reports/eval_checkpoint.json` | `src/evaluation/runner.py` | Resumable per-case evaluation state |
| `reports/golden_signals.json` | `scripts/generate_metrics.py` | Latency percentiles, per-agent and tool latency, tokens, estimated cost, accuracy, hallucination rate |
| `reports/dashboard.png` / `dashboard_data.csv` | `scripts/generate_dashboard.py` | Visual summary and its underlying rows |
| `reports/baseline/` | archived pre-fix runs | Artifacts that evidence the failures in `docs/failure-analysis.md` |

All identity-document numbers and dates of birth are redacted at the logging
boundary by `src/guardrails/pii.py`, so no artifact above contains them in
plaintext.

---

## 📚 Documentation

| Document | Purpose |
|---|---|
| [`ARCHITECTURE.md`](ARCHITECTURE.md) | Primary architecture and implementation reference |
| [`PLAN.md`](PLAN.md) | Implementation roadmap |
| [`PROGRESS.md`](PROGRESS.md) | Milestone status and execution log |
| [`docs/failure-analysis.md`](docs/failure-analysis.md) | Real observed failures with trace/span evidence, root causes and fixes |
| [`docs/risk-register.md`](docs/risk-register.md) | Risks, mitigations, committed controls, residual risk |
| [`docs/model-card.md`](docs/model-card.md) | Model, intended use, limitations, known failure modes, oversight |
| [`docs/compliance.md`](docs/compliance.md) | EU AI Act / NIST AI RMF / DPDP engineering mapping |
| [`docs/output-risk.md`](docs/output-risk.md) | LOW / MEDIUM / HIGH output classification and required oversight |

---

## 🧪 Tests

The suite is partitioned so day-to-day work does not pay for live API calls.

```bash
pytest -q -m "not integration"      # fast suite: logic, rules, local MCP, local RAG, persistence
pytest -q -m integration            # live Gemini and full graph execution
pytest -q                           # full suite (milestone validation)
```

---

## ⚠️ Scope

All applicant data, risk lists and policy documents in this repository are
synthetic. The system is a local prototype: it makes no binding onboarding
decision, calls no real KYC or sanctions API, and must not process real personal
data. See [`docs/model-card.md`](docs/model-card.md) for out-of-scope use and
[`docs/compliance.md`](docs/compliance.md) for known gaps.
