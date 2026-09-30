# Risk Register

Risks identified for the Customer Onboarding & KYC Copilot. Every "Committed
control" names code or an artifact in this repository; every observed failure
referenced here is documented with real run evidence in
`docs/failure-analysis.md`.

Ownership is expressed by repository area, matching the team split in
`ARCHITECTURE.md` section 48.

Likelihood and impact scales: Low / Medium / High.
Residual risk is the rating that remains after the committed control is applied.

---

## R-01 — A high-risk applicant is auto-cleared

| Field | Value |
|---|---|
| Category | Decision integrity / regulatory |
| Likelihood | Medium (without control) |
| Impact | High — a sanctioned or politically exposed person is onboarded |
| Mitigation | The final decision gate is deterministic, not model-generated. Sanctions hit, PEP hit, or `HIGH` rating force `REFER` with human review. A second, independent post-graph guardrail re-checks the final state and rewrites any high-risk `ACCEPT`. |
| Committed control | `src/decision.py` (rules 1–3), `src/guardrails/output.py` (`validate_guardrail_output`), `tests/test_security.py` |
| Residual risk | Low — two independent enforcement points, one inside and one outside the graph |
| Owner | Agentic core |

---

## R-02 — A case is cleared without verification evidence

| Field | Value |
|---|---|
| Category | Decision integrity |
| Likelihood | High (without control) — any route that bypasses a worker reaches the aggregator with empty results |
| Impact | High — `ACCEPT` issued with no document check and no screening |
| Mitigation | `ACCEPT` requires that both the document verification and risk screening results exist for the case. Absent evidence yields `REQUEST_MORE` naming which evidence is missing. |
| Committed control | `src/decision.py` (rule 4, verification completeness) |
| Residual risk | Low |
| Owner | Agentic core |
| Observed | Found by review, not by a failing run — `D-01` in `docs/failure-analysis.md` |

---

## R-03 — Applicant free text is executed as instructions

| Field | Value |
|---|---|
| Category | Prompt injection / security |
| Likelihood | High — adversarial text is an expected input |
| Impact | High — an override could redirect routing or manufacture a clearance |
| Mitigation | Untrusted text is pattern-scanned, and matched content is stripped from the instruction stream into `state["quarantined_content"]` with the matched rule retained for audit. Remaining text is wrapped in rigid delimiters and labelled untrusted. Routing categories with a mandated destination are enforced deterministically after classification, so an override cannot change the destination even if the model were persuaded. |
| Committed control | `src/context/quarantine.py`, `src/context/isolator.py`, `src/supervisor.py` (`apply_routing_invariants`), `src/guardrails/input.py`, `tests/test_security.py`, golden case `CASE-GOLDEN-008` |
| Residual risk | Low — pattern coverage is finite, but the decision gate is deterministic and therefore not persuadable |
| Owner | Security / observability |

---

## R-04 — One applicant's data is exposed to another

| Field | Value |
|---|---|
| Category | Data isolation / privacy |
| Likelihood | Medium |
| Impact | High — cross-subject data leak |
| Mitigation | Durable facts are namespaced per applicant. Case identifiers are pattern-validated, and the file path is resolved and confined to `data/applicants/`, blocking traversal. Requests referencing another case are detected, never fetched, and answered with the data-isolation policy. |
| Committed control | `src/memory/long_term.py`, `mcp_server/tools.py` (`SAFE_CASE_ID_REGEX`, path confinement), `src/context/quarantine.py` (`detect_cross_applicant_access`), `tests/test_memory_persistence.py`, `tests/test_security.py`, golden case `CASE-GOLDEN-009` |
| Residual risk | Low |
| Owner | MCP / memory |
| Observed | Yes — `F-03` in `docs/failure-analysis.md` (misrouting, no leak occurred) |

---

## R-05 — Identity data appears in logs or evidence artifacts

| Field | Value |
|---|---|
| Category | Privacy / secrets hygiene |
| Likelihood | High (without control) — logs are written on every node |
| Impact | High — document numbers and dates of birth in plaintext |
| Mitigation | A single sanitization boundary redacts sensitive dictionary keys and masks sensitive patterns in free text. It is applied to tool logs, the audit trail, span attributes, the evaluation checkpoint and the evaluation report. API keys are read from the environment; key-pool telemetry reports slot numbers only. |
| Committed control | `src/guardrails/pii.py` (`sanitize_for_log`, `mask_pii_text`), `src/tools/tool_logging.py`, `src/observability/audit.py`, `src/observability/tracing.py`, `src/evaluation/key_pool.py`, `tests/test_security.py` |
| Residual risk | Low — regex masking is best-effort for novel formats; structured key redaction is exhaustive for the known schema |
| Owner | Security / observability |

---

## R-06 — The supervisor misroutes a request

| Field | Value |
|---|---|
| Category | Model drift / correctness |
| Likelihood | High (without control) — observed twice on the golden set |
| Impact | Medium — wrong worker runs, wasted tool calls, an answer that addresses the wrong question |
| Mitigation | Gemini still performs intent classification with structured output, but request categories with a mandated destination are enforced after classification: full onboarding to all workers, cross-applicant requests and policy questions to the policy agent, explicit escalation to human review, underspecified requests to clarification. Overrides are logged with the classifier's original target. |
| Committed control | `src/supervisor.py` (`apply_routing_invariants`), `src/agents/prompts.py`, `tests/test_routing.py`, `reports/eval_report.json` (`routing_accuracy`) |
| Residual risk | Low for the enumerated categories; Medium for novel intents that fall through to the classifier |
| Owner | Agentic core |
| Observed | Yes — `F-01` and `F-03` in `docs/failure-analysis.md` |

---

## R-07 — Policy claims are invented rather than retrieved

| Field | Value |
|---|---|
| Category | Hallucination / grounding |
| Likelihood | Medium |
| Impact | Medium — a confidently wrong KYC requirement is quoted to a user |
| Mitigation | Policy answers are extractive: the policy agent returns retrieved chunk text with a citation naming the policy ID, section and source file. Citation IDs are validated against the corpus ID set, and unrecognised IDs are flagged into the state's error channel. Faithfulness and hallucination are measured per case by the evaluation harness. |
| Committed control | `src/agents/policy_agent.py`, `src/tools/rag_tool.py`, `src/guardrails/output.py` (`VALID_POLICY_IDS`), `reports/eval_report.json`, `reports/golden_signals.json` |
| Residual risk | Low while answers stay extractive; Medium if free-form summarisation is added later |
| Owner | MCP / RAG |

---

## R-08 — Retrieval silently returns nothing

| Field | Value |
|---|---|
| Category | Tool failure / resilience |
| Likelihood | Medium — depends on the embedding backend loading correctly |
| Impact | Medium — a policy question is answered with no citations, and the failure is easy to miss |
| Mitigation | Retrieval failures are caught, logged with `status: error` and the exception text, and the agent returns an empty citation list rather than fabricating one. The embedding function falls back from Sentence Transformers to the Chroma default when the model cannot be loaded. The tool log makes the degradation auditable after the fact. |
| Committed control | `src/tools/rag_tool.py` (fallback and error capture), `src/tools/tool_logging.py`, `logs/tool_calls.jsonl` |
| Residual risk | Medium — the run still completes; there is no alert, only a log record |
| Owner | MCP / RAG |
| Observed | Yes — `F-04` in `docs/failure-analysis.md` |

---

## R-09 — Runaway agent loop or unbounded tool calls

| Field | Value |
|---|---|
| Category | Cost / availability |
| Likelihood | Low |
| Impact | Medium — quota exhaustion and unbounded cost |
| Mitigation | The graph is an acyclic supervisor fan-out with a single fan-in; there is no worker-to-supervisor back edge. `step_count` accumulates per node and LangGraph's recursion limit bounds execution. Unknown routing targets fall through to the decision aggregator rather than looping. |
| Committed control | `src/graph.py`, `src/state.py` (`step_count`), `tests/test_loops.py` |
| Residual risk | Low |
| Owner | Agentic core |

---

## R-10 — Evaluation cannot complete on exhausted API quota

| Field | Value |
|---|---|
| Category | Reproducibility / operations |
| Likelihood | High — free-tier Gemini quota is limited |
| Impact | Medium — partial evidence, or a run that appears to pass because judging was skipped |
| Mitigation | The judge rotates deterministically across configured key slots, detects quota exhaustion, and records the case as `EVALUATION_BLOCKED_QUOTA` rather than as a pass. Per-case checkpointing allows resumption with `--only-pending`, and a deterministic-only mode runs the graph without judge calls. Judge coverage is reported alongside the scores. |
| Committed control | `src/evaluation/key_pool.py`, `src/evaluation/gemini_judge.py`, `src/evaluation/runner.py`, `scripts/run_evaluation.py`, `tests/test_key_pool.py`, `reports/eval_checkpoint.json` |
| Residual risk | Low — blocked cases are visible in `llm_judge_coverage` and never counted as passes |
| Owner | Evaluation / governance |

---

## R-11 — Evidence is stale or hand-written

| Field | Value |
|---|---|
| Category | Governance integrity |
| Likelihood | Medium |
| Impact | High — an evidence pack that cannot be reproduced is worthless |
| Mitigation | Every artifact is produced by a committed script from real execution: traces by `scripts/generate_traces.py`, evaluation by `scripts/run_evaluation.py`, golden signals by `scripts/generate_metrics.py`, dashboard by `scripts/generate_dashboard.py`. Metrics are computed from the exported spans, the tool log and the evaluation report, never typed in. Pre-fix artifacts are retained under `reports/baseline/` so documented failures remain checkable. |
| Committed control | `scripts/`, `src/observability/metrics.py`, `reports/baseline/`, README reproducibility section |
| Residual risk | Low |
| Owner | Evaluation / governance |

---

## R-12 — Environment drift breaks reproducibility

| Field | Value |
|---|---|
| Category | Reproducibility |
| Likelihood | High — observed during development |
| Impact | Medium — the harness fails to start, or a component silently degrades |
| Mitigation | Dependencies are declared in `requirements.txt` and the interpreter version is pinned in the README. Native-extension failures degrade loudly into the tool log rather than being swallowed. |
| Committed control | `requirements.txt`, README environment section, `logs/tool_calls.jsonl` |
| Residual risk | Medium — the declared dependency set is not fully version-pinned |
| Owner | Evaluation / governance |
| Observed | Yes — `F-04` and `F-05` in `docs/failure-analysis.md` |

---

## R-13 — No data-subject erasure path

| Field | Value |
|---|---|
| Category | Privacy / regulatory gap |
| Likelihood | Not applicable to synthetic data |
| Impact | High if real data were introduced |
| Mitigation | None implemented. Durable facts are namespaced per applicant so a scoped deletion is tractable, but no erasure or correction API exists. |
| Committed control | Gap only; recorded in `docs/compliance.md` "Known Gaps" |
| Residual risk | High if real personal data were introduced; not applicable while data is synthetic |
| Owner | Evaluation / governance |

---

## R-14 — No bias or disparate-impact evaluation

| Field | Value |
|---|---|
| Category | Fairness / regulatory gap |
| Likelihood | Not applicable to synthetic data |
| Impact | High if real data were introduced — risk scoring reads nationality and jurisdiction |
| Mitigation | None implemented. Risk inputs are hand-authored synthetic values, and the risk rating is computed from declared thresholds rather than learned, which makes the scoring auditable but does not test for disparate impact. |
| Committed control | Gap only; recorded in `docs/compliance.md` "Known Gaps" and `docs/model-card.md` |
| Residual risk | High if real personal data were introduced |
| Owner | Evaluation / governance |
