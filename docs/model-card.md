# Model Card — Customer Onboarding & KYC Copilot

## System Summary

A local, multi-agent copilot that assists a KYC analyst with customer onboarding
over synthetic data. A supervisor classifies intent and routes to specialist
workers; the workers gather evidence from deterministic tools and a policy corpus;
a deterministic aggregator issues the final verdict.

This is not a model. It is an agentic system that uses a third-party model for
classification and explanation, and deterministic code for every consequential
decision.

| Property | Value |
|---|---|
| Model provider | Google Gemini (sole provider) |
| Model | `gemini-2.5-flash` (configurable via `GEMINI_MODEL`) |
| Model role | Intent classification with structured output; evaluation judging |
| Fine-tuning | None. No training, no fine-tuning, no weight modification |
| Orchestration | LangGraph `StateGraph` with SQLite checkpointing |
| Tools | MCP server exposing `get_applicant_case`, `verify_document`, `screen_risk_lists`, and the `kyc-policy://corpus` resource |
| Retrieval | Chroma + Sentence Transformers over 7 synthetic policy documents |
| Memory | Three tiers: working state, SQLite episodic checkpoints, namespaced durable facts |
| Observability | OpenTelemetry + OpenInference, exported to `traces/phoenix_spans.parquet` |
| Evaluation | DeepEval with Gemini as judge, over a 12-case synthetic golden set |
| Deployment | Local only. Not deployed, not served, no users |

---

## Intended Use

Intended for engineering demonstration and evaluation of an agentic KYC assist
pattern:

- routing an onboarding case to document verification and risk screening;
- assembling document and screening evidence for an analyst;
- answering KYC policy questions with citations to the corpus;
- producing a deterministic `ACCEPT` / `REQUEST_MORE` / `REFER` recommendation;
- escalating risk-bearing cases to a human review gate.

The intended user is a compliance analyst or an engineer evaluating the
architecture. The system produces a recommendation and its evidence; it does not
have authority to onboard a customer.

---

## Out-of-Scope Use

Do not use this system for any of the following:

- processing real customer identity data;
- making a binding onboarding, credit or account-access decision;
- sanctions or PEP screening of record — the lists are synthetic fixtures, not
  OFAC, UN, EU or any real list;
- producing regulatory advice, or output relied on as legal advice;
- fully automated clearance of any applicant without human oversight of the
  high-risk outputs defined in `docs/output-risk.md`;
- any use that requires bias, fairness or disparate-impact assurances, which have
  not been evaluated.

---

## Data

All data is synthetic and committed to the repository.

| Dataset | Location | Notes |
|---|---|---|
| Applicant cases | `data/applicants/`, `data/sample_case.json`, `data/case_*.json` | Hand-authored; names carry a `-Synthetic` marker |
| PEP and sanctions lists | `data/risk_lists/pep.json`, `data/risk_lists/sanctions.json` | Synthetic fixtures with no relationship to any real list |
| KYC policy corpus | `data/policy_corpus/` (`KYC-001` … `KYC-007`) | Synthetic policy text; does not reproduce any regulator's wording |
| Golden evaluation set | `data/golden_set.json` | 12 cases, version-stamped, covering accept, request-more, refer, injection, cross-applicant, policy, ambiguous and memory-recall paths |

No personal data of any real individual is present. No dataset is used for
training, because nothing is trained.

---

## How the Decision Is Made

The model does not decide. The rule order in `src/decision.py` is:

1. sanctions match → `REFER`, human review required;
2. PEP match → `REFER`, human review required;
3. risk rating `HIGH` → `REFER`, human review required;
4. document or risk evidence absent → `REQUEST_MORE`;
5. documents missing, incomplete or failed → `REQUEST_MORE`;
6. otherwise → `ACCEPT`.

`ACCEPT` is therefore unreachable for any applicant with a risk-list hit or a
`HIGH` rating, and unreachable for any case where verification did not actually
run. `src/guardrails/output.py` re-checks this after the graph completes and
rewrites a violating `ACCEPT` to `REFER`.

---

## Performance

Accuracy, quality and cost signals are not stated here in prose because they are
machine-generated and change with each run. Read them from:

| Signal | Artifact |
|---|---|
| Per-case pass/fail, decision / routing / human-review accuracy | `reports/eval_report.json` |
| Faithfulness, answer relevancy, hallucination (Gemini judge) | `reports/eval_report.json` |
| p50/p95 latency, per-agent latency, tool latency, tokens, estimated cost | `reports/golden_signals.json` |
| Visual summary and underlying rows | `reports/dashboard.png`, `reports/dashboard_data.csv` |
| Span-level execution evidence | `traces/phoenix_spans.parquet` |

Metric caveats:

- The golden set has 12 cases. Accuracy on 12 cases is an architectural coverage
  check, not a statistical estimate; confidence intervals are wide and are not
  reported.
- Faithfulness and hallucination are judged by `gemini-2.5-flash`. The judge and
  the system under test share a provider, so judge agreement is not independent.
- Policy answers are extractive, which inflates faithfulness by construction.
  This is a property of the design, not evidence of model quality.
- Estimated cost is computed from measured token counts and published list
  prices, not from billed usage.
- Latency figures include real network round-trips to the Gemini API and vary
  substantially between runs.

---

## Known Failure Modes

Each entry below was observed in a real run. Trace IDs, span IDs, log records and
root causes are in `docs/failure-analysis.md`; pre-fix artifacts are retained in
`reports/baseline/`.

| ID | Failure | Status |
|---|---|---|
| `F-01` | A policy-only question was broadcast to all workers instead of the policy agent | Fixed — deterministic routing invariant |
| `F-02` | Answer relevancy scored 0.33 because the onboarding rationale was judged against a policy question | Fixed — the judged artifact is now the grounded policy answer for question-style requests |
| `F-03` | A request for another applicant's records was routed to document verification | Fixed — detector plus routing invariant; no data was disclosed |
| `F-04` | Policy retrieval returned zero chunks after the embedding backend failed to load | Fixed — documented in-process fallback retriever; backend recorded per call |
| `F-05` | Every onboarding case failed at risk screening on an MCP tool timeout | Fixed — Presidio initialisation made lazy and guarded; call budget widened |
| `D-01` | `ACCEPT` was reachable with no verification evidence (found by review, not observed) | Fixed — verification-completeness rule in the aggregator |

Residual failure modes that are **not** fixed:

- Novel intents outside the enumerated routing categories still depend on model
  classification and can be misrouted.
- Prompt-injection detection is pattern-based, so novel phrasings can pass the
  scanner. The deterministic decision gate is the backstop, not the scanner.
- A retrieval failure or a fallback to the in-process index is recorded in
  `logs/tool_calls.jsonl`, but nothing alerts at runtime.
- Chroma's compiled vector index does not run on the verified host, so retrieval
  evidence here comes from the exact NumPy fallback rather than from Chroma's
  approximate index.
- The system has no mechanism to detect that a synthetic risk list is stale or
  incomplete relative to any real-world list.

---

## Human Oversight Requirements

| Output tier | Oversight |
|---|---|
| HIGH — risk classification, final decision | Mandatory. `REFER` terminates at the human review gate; a compliance officer sign-off is required and cannot be automated away |
| MEDIUM — document assessment, routing | Traceable rather than gated. Every verdict is in `logs/tool_calls.jsonl` and every routing decision in `logs/agent_actions.jsonl` |
| LOW — policy explanation, clarification | None required; answers are extractive and cited |

Refusal behaviour is defined in `docs/output-risk.md`: instruction overrides are
quarantined, and cross-applicant requests are answered with the data-isolation
policy rather than with data.

---

## Limitations

- Synthetic data only. Nothing here demonstrates behaviour on real identity
  documents, real sanctions lists or real applicant language.
- No fairness, bias or disparate-impact evaluation, despite risk scoring reading
  nationality and jurisdiction.
- No data-subject erasure or correction path.
- The policy corpus is synthetic, so a correct answer means "correct with respect
  to this corpus", not "correct in law".
- Single-provider dependency: Gemini is used both for classification and for
  judging, so a provider-wide behavioural change affects both at once.
- Free-tier API quota limits evaluation throughput. Blocked cases are reported as
  `EVALUATION_BLOCKED_QUOTA` and are never counted as passes.
- Local, single-process prototype. No concurrency, authentication, rate limiting
  or multi-tenant isolation beyond per-applicant memory namespacing.

---

## Provenance and Reproducibility

The commands that regenerate every artifact cited above are in the README
reproducibility section. Nothing in this card is asserted from memory: each claim
either points at code or at a machine-generated artifact.
