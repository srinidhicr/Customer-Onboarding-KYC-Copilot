# KYC-004: Politically Exposed Persons (PEP) Policy

## §4.1 Definition
A Politically Exposed Person (PEP) is an individual who holds, or has held
within the last 12 months, a prominent public function (synthetic definition
for this exercise), or is a known close associate or family member of such a
person.

## §4.2 Screening Requirement
Every onboarding case must be screened against the synthetic PEP list
(data/risk_lists/pep.json) by name before a decision can be finalized. A case
that skips PEP screening cannot proceed to the Decision Agent.

## §4.3 Mandatory Human Review
A PEP match is never auto-cleared by the system, regardless of the customer's
baseline risk factors or document verification outcome. Any PEP match forces:
- risk_rating = HIGH
- decision = REFER
- human_review_required = true

This is a deterministic governance rule and must not be delegated to model
judgment at decision time.

## §4.4 False Positive Handling
If a name partially matches a PEP list entry but supporting details (date of
birth range, nationality) clearly differ, the match may be flagged as
"possible_pep_low_confidence" but must still route to human review per §4.3;
the system itself does not have authority to dismiss a PEP match.
