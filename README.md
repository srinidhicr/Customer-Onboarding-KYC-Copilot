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
- Python 3.11+
- Google Gemini API Key

### Setup Environment
```bash
# Create and activate virtual environment
python3.11 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy and configure environment variables
cp .env.example .env
```

### CLI Usage
```bash
# View CLI help
python -m src.cli --help

# Check configuration
python -m src.cli info
```
