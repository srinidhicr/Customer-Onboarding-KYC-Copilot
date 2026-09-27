# KYC-006: Enhanced Due Diligence (EDD)

## §6.1 EDD Triggers
Enhanced Due Diligence is required whenever any of the following apply:
- Customer is classified HIGH risk (see KYC-003 §3.3)
- A PEP or sanctions match is found (KYC-004, KYC-005)
- Customer's name does not clearly match across submitted documents (KYC-001
  §1.4)
- Source of funds cannot be established from the documents provided

## §6.2 Additional Documentation
Under EDD, the copilot should note that additional documentation would
typically be required (e.g. source-of-wealth statement, senior management
sign-off) in the decision reasons, even though collecting that additional
documentation is outside the scope of this system.

## §6.3 Name Mismatch Escalation
A substantive name mismatch between identity and address-proof documents
(per KYC-001 §1.4) must be escalated to human review with reason
"name_mismatch_edd" rather than silently failing document verification.

## §6.4 EDD Does Not Override Mandatory REFER
EDD is a documentation and review intensity requirement. It never substitutes
for the mandatory REFER outcomes defined in KYC-004 §4.3 and KYC-005 §5.2 — a
PEP or sanctions match still routes straight to REFER regardless of EDD notes.
