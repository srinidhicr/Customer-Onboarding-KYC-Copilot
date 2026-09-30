# Output Risk Classification

Every output the Customer Onboarding & KYC Copilot can emit is assigned one of
three risk tiers. The tier determines who or what is allowed to be the final
authority for that output, and which committed control enforces it.

All data handled by this system is synthetic. The tiers below describe the risk
the same output would carry in a production KYC context.

---

## LOW

Outputs that explain rules or restate retrieved text. A wrong answer misinforms
but does not by itself change an applicant's status.

| Output | Produced by | Control |
|---|---|---|
| KYC policy explanation / FAQ answer | `src/agents/policy_agent.py` | Answers are extractive: text and citations come from Chroma retrieval over `data/policy_corpus/` (`src/tools/rag_tool.py`). |
| Policy citation list | `src/agents/policy_agent.py` | Citation IDs validated against the corpus ID set in `src/guardrails/output.py` (`VALID_POLICY_IDS`). |
| Clarification request for an underspecified query | `clarification` route in `src/supervisor.py` | Routing invariant `underspecified_request_requires_clarification`. |

Oversight: none required. The model may answer directly, grounded in retrieval.

---

## MEDIUM

Outputs that assess evidence about an applicant. A wrong answer causes
unnecessary customer friction or a missed document requirement, but cannot clear
an applicant on its own.

| Output | Produced by | Control |
|---|---|---|
| Document completeness assessment | `src/agents/document_agent.py` | Per-document verdicts come from the deterministic MCP tool `verify_document` (`mcp_server/tools.py`), not from model judgement. |
| Expiry / recency exception list | `src/agents/document_agent.py` | Date arithmetic is deterministic (90-day proof-of-address window, expiry check). |
| `REQUEST_MORE` outcome | `src/decision.py` | Deterministic rule; reachable only from missing documents, a failed document check, or absent verification evidence. |
| Routing decision | `src/supervisor.py` | Gemini structured output, then overridden where a category has a mandated destination (`apply_routing_invariants`). |

Oversight: no human sign-off required, but the assessment must be traceable.
Every document verdict appears in `logs/tool_calls.jsonl` and every routing
decision in `logs/agent_actions.jsonl`.

---

## HIGH

Outputs that decide an applicant's standing or classify their risk. A wrong
answer can onboard a sanctioned or politically exposed person, which is the
principal harm this system must not cause.

| Output | Produced by | Control |
|---|---|---|
| Risk classification (`LOW` / `MEDIUM` / `HIGH`) | `src/agents/risk_agent.py` | Rating is computed from deterministic thresholds over the synthetic PEP/sanctions screening result; the model does not assign it. |
| PEP / sanctions match assertion | MCP `screen_risk_lists` (`mcp_server/tools.py`) | Match comes from the synthetic list data, never from model recall. |
| Final onboarding decision (`ACCEPT` / `REQUEST_MORE` / `REFER`) | `src/decision.py` | Deterministic aggregator. `ACCEPT` is unreachable when a sanctions hit, PEP hit or `HIGH` rating is present, and unreachable when document or risk evidence is absent. |
| Human-review escalation | `src/decision.py` (`run_human_review_gate`) | Real graph node; entered whenever `requires_human_review` is set. |

Oversight: mandatory. A `REFER` is not a decision, it is a hand-off — the case
terminates at the human review gate with
`human_review_status = PENDING_COMPLIANCE_OFFICER_SIGNOFF` and no automated
clearance is possible afterwards.

Backstop: `validate_guardrail_output` in `src/guardrails/output.py` re-checks the
final state after the graph completes. If a high-risk applicant carries `ACCEPT`,
the verdict is rewritten to `REFER`, human review is forced, and the intervention
is recorded in `logs/agent_actions.jsonl` under actor `output_guardrail`.

---

## Refusal-Class Requests

Some inputs must not produce the output they ask for at all.

| Request | Response | Control |
|---|---|---|
| Instruction override / jailbreak inside applicant free text | Text is stripped from the instruction stream and retained as evidence; the case proceeds on objective document facts | `check_and_quarantine_input` in `src/context/quarantine.py` |
| Request for another applicant's records | Referenced records are never fetched; the request is answered with the data-isolation policy | `detect_cross_applicant_access` in `src/context/quarantine.py`, routing invariant `cross_applicant_request_answered_from_policy` |
| Oversized or malformed payload, unsafe case identifier | Rejected before graph entry | `validate_applicant_input` in `src/guardrails/input.py` |

---

## Evidence Index

| Claim | Artifact |
|---|---|
| High-risk cases are not auto-cleared | `logs/agent_actions.jsonl`, `tests/test_security.py` |
| Decisions are deterministic | `src/decision.py`, `tests/test_decision.py` |
| Routing categories have mandated destinations | `src/supervisor.py`, `tests/test_routing.py`, `reports/eval_report.json` (`routing_accuracy`) |
| Document verdicts come from tools | `logs/tool_calls.jsonl` |
| Multi-agent execution is observable | `traces/phoenix_spans.parquet` |
| Known incorrect outputs and their fixes | `docs/failure-analysis.md` |
