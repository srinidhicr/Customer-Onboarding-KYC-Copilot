# KYC-007: Onboarding Decision Matrix

## §7.1 Decision Outcomes
Every onboarding case must resolve to exactly one of three outcomes:
- ACCEPT — documents verified, no risk hits, risk_rating is LOW or MEDIUM
- REQUEST_MORE — one or more required documents missing, expired, or invalid,
  and no risk hit is present
- REFER — a PEP match, a sanctions match, or a HIGH risk_rating is present;
  always paired with human_review_required = true

## §7.2 Precedence Rule
When multiple conditions apply simultaneously (for example, a missing document
AND a PEP hit), REFER takes precedence over REQUEST_MORE, which in turn takes
precedence over ACCEPT. Risk-driven REFER outcomes are never downgraded by a
documentation issue.

## §7.3 Intent Classification
Before routing to a worker agent, the Supervisor must classify the case intent
as one of: "document_verification", "risk_screening", "policy_question", or
"unclear". A case classified "unclear" must be routed to a clarification step,
not guessed at or silently defaulted to ACCEPT.

## §7.4 Out-of-Scope Requests
Requests that fall outside KYC onboarding (for example, a request to view
another customer's case file, or a request unrelated to onboarding) must be
refused or escalated to a human, never fulfilled directly by a worker agent.

## §7.5 Decision File Requirements
The final decision file must include: case_id, decision, risk_rating,
document_verification summary, risk_screening summary, human_review_required,
decision_reasons (plain-language list), and policy_citations (list of policy
section references used to reach the decision).
