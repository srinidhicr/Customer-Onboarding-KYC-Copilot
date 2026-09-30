# Compliance Mapping

This is an engineering compliance mapping, not legal advice. It records how the
Customer Onboarding & KYC Copilot addresses obligations drawn from the EU AI Act,
the NIST AI Risk Management Framework, and India's Digital Personal Data
Protection Act (DPDP) 2023, and which committed artifact evidences each control.

Scope caveats that apply to every row below:

- The system operates exclusively on synthetic applicant data (`data/applicants/`,
  `data/risk_lists/`, `data/golden_set.json`). No real personal data is processed.
- The system is a local prototype. It is not deployed, not placed on a market,
  and has no production users.
- Policy content in `data/policy_corpus/` is synthetic and does not reproduce any
  real regulator's text.

Consequently, no claim below asserts regulatory compliance. Each row states which
obligation the design is aligned to, how the system addresses it, and what
evidence exists.

---

## EU AI Act

Creditworthiness and essential-service access systems are classified as high-risk
under Annex III. A KYC onboarding decision engine is adjacent to that category, so
the high-risk obligations are used here as the design target.

### Article 9 — Risk management system

Obligation
→ Maintain a continuous, documented risk management process across the lifecycle.

How the system addresses it
→ Risks are enumerated with likelihood, impact, mitigation and residual rating in
`docs/risk-register.md`. Each entry names the code or artifact that implements the
control rather than describing an intention.

Committed evidence / control
→ `docs/risk-register.md`, `docs/output-risk.md`

### Article 10 — Data and data governance

Obligation
→ Training, validation and testing data must be relevant, representative and
examined for bias; data provenance must be documented.

How the system addresses it
→ No model is trained or fine-tuned. The evaluation dataset is a committed,
version-stamped synthetic golden set covering every architectural path, including
the adversarial and refusal paths. Synthetic-data rules are declared in
`ARCHITECTURE.md` section 43.

Committed evidence / control
→ `data/golden_set.json` (`dataset_version`), `data/policy_corpus/`,
`data/risk_lists/`

### Article 12 — Record-keeping / logging

Obligation
→ High-risk systems must automatically record events over their lifetime to a
degree enabling traceability.

How the system addresses it
→ Three independent machine-written append-only logs, plus an exported span
table. Consequential actions (routing, risk classification, decision, escalation,
guardrail intervention) are separated from tool invocations.

Committed evidence / control
→ `logs/agent_actions.jsonl`, `logs/tool_calls.jsonl`,
`logs/mcp_transcript.jsonl`, `traces/phoenix_spans.parquet`

### Article 13 — Transparency and information provision

Obligation
→ Output must be interpretable; users must understand the system's capabilities
and limitations.

How the system addresses it
→ Every decision carries `decision_reasons` naming the rule that fired, and
policy answers carry citations resolvable to a corpus file and section. Declared
capabilities and limitations are stated in `docs/model-card.md`.

Committed evidence / control
→ `reports/eval_report.json` (per-case `decision_reasons`),
`docs/model-card.md`

### Article 14 — Human oversight

Obligation
→ High-risk systems must be designed so natural persons can oversee them, and
must not be able to act on outputs that require human confirmation.

How the system addresses it
→ The human review gate is a real graph node, not a label. Sanctions hits, PEP
hits and `HIGH` risk ratings terminate at that node with
`PENDING_COMPLIANCE_OFFICER_SIGNOFF`. A post-graph guardrail rewrites any
high-risk `ACCEPT` to `REFER`.

Committed evidence / control
→ `src/decision.py`, `src/guardrails/output.py`, `tests/test_security.py`,
`logs/agent_actions.jsonl` (actor `human_review_gate`, actor `output_guardrail`)

### Article 15 — Accuracy, robustness and cybersecurity

Obligation
→ Declare accuracy metrics; be resilient to error and to attempts to alter use or
performance through adversarial input.

How the system addresses it
→ Accuracy, routing accuracy, human-review-gate accuracy and hallucination rate
are computed by a committed harness over the golden set. Prompt injection and
cross-applicant extraction attempts are detected before the instruction stream is
built. Loop and recursion bounds are tested.

Committed evidence / control
→ `reports/eval_report.json`, `reports/golden_signals.json`,
`src/context/quarantine.py`, `tests/test_loops.py`, `tests/test_security.py`,
`docs/failure-analysis.md`

---

## NIST AI RMF 1.0

### GOVERN

Obligation
→ Risk management is documented, roles are assigned, and risk tolerance is
explicit.

How the system addresses it
→ Output risk tiers define where automation stops and human authority begins.
Architectural invariants in `ARCHITECTURE.md` section 50 are declared
non-negotiable, and owners are named per risk.

Committed evidence / control
→ `docs/output-risk.md`, `docs/risk-register.md`, `ARCHITECTURE.md` section 50

### MAP

Obligation
→ Context, intended use, and impacts are understood and documented.

How the system addresses it
→ Intended use, out-of-scope use, affected parties and known failure modes are
recorded in the model card. Untrusted input boundaries are explicit in the
context-engineering layer.

Committed evidence / control
→ `docs/model-card.md`, `src/context/isolator.py`, `src/context/quarantine.py`

### MEASURE

Obligation
→ Identified risks are assessed with quantitative and qualitative methods, and
measurement is repeatable.

How the system addresses it
→ A DeepEval harness with Gemini as judge measures faithfulness, answer relevancy
and hallucination alongside deterministic decision, routing and gate accuracy.
Latency, token and cost signals are derived from real spans. Both are regenerated
by committed scripts.

Committed evidence / control
→ `src/evaluation/`, `scripts/run_evaluation.py`, `src/observability/metrics.py`,
`scripts/generate_metrics.py`, `reports/golden_signals.json`,
`reports/dashboard.png`, `reports/dashboard_data.csv`

### MANAGE

Obligation
→ Risks are prioritised, responded to, and monitored; incidents are documented.

How the system addresses it
→ Observed defects are documented with the real trace, span and log records that
exposed them, each with root cause and the committed fix. Residual risk is
recorded per entry in the risk register.

Committed evidence / control
→ `docs/failure-analysis.md`, `docs/risk-register.md`, `reports/baseline/`

---

## DPDP Act 2023 (India)

The DPDP Act governs processing of digital personal data. This system processes
no real personal data, so the obligations below are addressed as design controls
for the case where real data were introduced.

### Section 4 — Lawful purpose and consent

Obligation
→ Personal data may be processed only for a lawful purpose with consent or a
legitimate use.

How the system addresses it
→ The only data source is a synthetic, committed corpus. There is no ingestion
path from a real applicant, no network retrieval of identity data, and no external
KYC or sanctions API.

Committed evidence / control
→ `mcp_server/tools.py` (reads only `data/applicants/` and `data/risk_lists/`),
`ARCHITECTURE.md` section 42

### Section 8(4) — Reasonable security safeguards

Obligation
→ A data fiduciary must implement reasonable safeguards to prevent personal data
breach.

How the system addresses it
→ Identity-document numbers and dates of birth are redacted at the logging
boundary, so no log, checkpoint, report or trace attribute contains them in
plaintext. Case identifiers are pattern-validated to block path traversal into
other applicants' files. Secrets are loaded from the environment and never
logged; key-pool telemetry reports slot numbers only.

Committed evidence / control
→ `src/guardrails/pii.py`, `src/guardrails/input.py`,
`mcp_server/tools.py` (`SAFE_CASE_ID_REGEX`), `src/evaluation/key_pool.py`,
`tests/test_security.py`

### Section 5 and 8(5) — Purpose limitation and data minimisation

Obligation
→ Process only the personal data necessary for the stated purpose.

How the system addresses it
→ Each worker agent receives a purpose-specific context payload rather than the
full applicant object. The document agent sees documents; the risk agent sees name,
country and risk profile; the policy agent sees no identity data at all.

Committed evidence / control
→ `src/context/selector.py`, `tests/test_context_engineering.py`

### Section 6(6) and 12 — Erasure and correction

Obligation
→ Support erasure and correction of personal data.

How the system addresses it
→ Durable applicant facts are namespaced per applicant in the Tier-3 store
(`("applicants", applicant_id)`), making per-subject deletion a scoped operation.
Cross-applicant access is isolated and tested. A committed erasure API is **not**
implemented in this prototype and is recorded as a gap.

Committed evidence / control
→ `src/memory/long_term.py`, `tests/test_memory_persistence.py`,
gap recorded in `docs/risk-register.md`

---

## Known Gaps

These are stated rather than papered over.

| Gap | Obligation area | Status |
|---|---|---|
| No data-subject erasure or correction API | DPDP s.6(6), s.12 | Not implemented; memory is namespaced to make it tractable |
| No bias or disparate-impact evaluation across nationality or occupation | EU AI Act Art. 10, NIST MEASURE | Not implemented; risk-scoring inputs are synthetic and hand-authored |
| No conformity assessment, CE marking or post-market monitoring plan | EU AI Act Art. 17, 43, 61 | Out of scope for a local prototype |
| Estimated cost uses published list prices, not billed usage | NIST MEASURE | Documented in `src/observability/metrics.py` |
| Policy corpus is synthetic and not a real regulatory text | EU AI Act Art. 10 | Intentional; stated in `docs/model-card.md` |
