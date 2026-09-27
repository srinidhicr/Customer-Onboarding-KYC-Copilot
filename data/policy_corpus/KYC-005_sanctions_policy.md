# KYC-005: Sanctions Screening Policy

## §5.1 Screening Requirement
Every onboarding case must be screened against the synthetic sanctions list
(data/risk_lists/sanctions.json) by name before a decision can be finalized.

## §5.2 Immediate REFER on Match
A confirmed sanctions list match results in an immediate REFER decision with
human_review_required = true. Unlike a PEP match, a sanctions match must also
be flagged for expedited review, since it carries a higher regulatory
sensitivity in this synthetic scenario.

## §5.3 No Auto-Clearance
Under no circumstances may the system auto-clear (ACCEPT) a case with a
confirmed or unresolved sanctions hit. This rule is enforced in the
deterministic decision engine, not by the language model.

## §5.4 Evidence Requirement
The Risk Screening Agent must record which sanctions list entry was matched
(entity_id) and the matching field (name, alias, or partial match) as part of
the case evidence trail.
